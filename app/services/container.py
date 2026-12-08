"""Builds and holds the long-lived objects (corpus, index, agent) for the process."""

from __future__ import annotations

import threading
from functools import lru_cache

from app.agent.forecast_agent import ForecastAgent
from app.core.config import get_settings
from app.core.llm import get_chat_model
from app.extraction.service import FinancialDataService
from app.ingestion.corpus import DocumentCorpus
from app.rag.embeddings import build_embeddings
from app.rag.vector_index import TranscriptIndex


class Container:
    def __init__(self) -> None:
        settings = get_settings()
        self.corpus = DocumentCorpus(settings)
        self.financial_service = FinancialDataService(self.corpus, llm_factory=get_chat_model)
        self._index: TranscriptIndex | None = None
        self._lock = threading.Lock()

    @property
    def index(self) -> TranscriptIndex:
        # Embedding model loads lazily: first use may download it (~70 MB)
        with self._lock:
            if self._index is None:
                self._index = TranscriptIndex(self.corpus, build_embeddings(get_settings().embedding_model))
            return self._index

    def agent(self) -> ForecastAgent:
        return ForecastAgent(self.corpus, self.financial_service, self.index, get_chat_model)


@lru_cache
def get_container() -> Container:
    return Container()
