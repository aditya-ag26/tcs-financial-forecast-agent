"""Transcript vector index: build once per corpus fingerprint, persist, query per quarter."""

from __future__ import annotations

import json
import logging
import threading

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore

from app.core.config import get_settings
from app.core.periods import Period
from app.ingestion.corpus import DocumentCorpus
from app.rag.chunking import chunk_transcript

logger = logging.getLogger(__name__)


class TranscriptIndex:
    """InMemoryVectorStore is plenty for a few hundred chunks and needs no extra service.
    It is persisted to JSON so restarts don't re-embed."""

    _lock = threading.Lock()

    def __init__(self, corpus: DocumentCorpus, embeddings: Embeddings):
        self.corpus = corpus
        self.embeddings = embeddings
        self.settings = get_settings()
        self.store: InMemoryVectorStore | None = None
        self.chunks: dict[str, Document] = {}
        self._fingerprint: str | None = None

    def _paths(self, fp: str):
        tag = getattr(self.embeddings, "model_name", "emb").replace("/", "_")
        base = self.settings.index_dir / f"transcripts_{fp}_{tag}"
        return base.with_suffix(".store.json"), base.with_suffix(".chunks.json")

    def ensure(self) -> "TranscriptIndex":
        fp = self.corpus.fingerprint()
        if self.store is not None and fp == self._fingerprint:
            return self
        with self._lock:
            store_path, chunks_path = self._paths(fp)
            if store_path.exists() and chunks_path.exists():
                self.store = InMemoryVectorStore.load(str(store_path), self.embeddings)
                raw = json.loads(chunks_path.read_text(encoding="utf-8"))
                self.chunks = {c["metadata"]["chunk_id"]: Document(**c) for c in raw}
                logger.info("Loaded transcript index (%d chunks)", len(self.chunks))
            else:
                self._build()
                store_path.parent.mkdir(parents=True, exist_ok=True)
                self.store.dump(str(store_path))
                chunks_path.write_text(
                    json.dumps([{"page_content": d.page_content, "metadata": d.metadata} for d in self.chunks.values()]),
                    encoding="utf-8",
                )
            self._fingerprint = fp
        return self

    def _build(self) -> None:
        docs: list[Document] = []
        for period in self.corpus.available_periods("transcript"):
            ref = self.corpus.get("transcript", period)
            docs.extend(
                chunk_transcript(self.corpus.pages(ref), period, ref.url,
                                 self.settings.chunk_size, self.settings.chunk_overlap)
            )
        self.store = InMemoryVectorStore(self.embeddings)
        if docs:
            self.store.add_documents(docs, ids=[d.metadata["chunk_id"] for d in docs])
        self.chunks = {d.metadata["chunk_id"]: d for d in docs}
        logger.info("Built transcript index: %d chunks from %d transcripts",
                    len(docs), len({d.metadata["period"] for d in docs}))

    def quarters(self) -> list[Period]:
        return sorted({Period.from_key(d.metadata["period"]) for d in self.chunks.values()}, reverse=True)

    def search(self, query: str, periods: list[Period] | None = None, k_per_quarter: int = 4) -> list[Document]:
        """Top-k per quarter, so every quarter is represented (needed for 'recurring' themes)."""
        self.ensure()
        periods = periods or self.quarters()
        hits: list[Document] = []
        for p in periods:
            results = self.store.similarity_search_with_score(
                query, k=k_per_quarter, filter=lambda d, key=p.key: d.metadata.get("period") == key
            )
            for doc, score in results:
                doc.metadata["score"] = round(float(score), 4)
                hits.append(doc)
        return hits
