"""The local document corpus: discovery, download, text extraction and a manifest.

Layout under ``data/``::

    raw/<doc_type>/<YYYY-MM>.pdf      downloaded PDFs
    raw/manual/<doc_type>_<YYYY-MM>.pdf   files you drop in yourself (take priority)
    processed/<doc_type>_<YYYY-MM>.txt    extracted text, pages separated by form feeds
    manifest.json                     what we have and where it came from
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from app.core.config import Settings, get_settings
from app.core.periods import Period, verify_period_in_text
from app.ingestion.http import DownloadError, download_pdf, fetch_text
from app.ingestion.models import DocType, DocumentRef
from app.ingestion.pdf_text import extract_pages, join_pages, split_pages
from app.ingestion.screener import parse_screener_page

logger = logging.getLogger(__name__)

_MANUAL_NAME = re.compile(r"^(results|transcript|factsheet)_(\d{4}-\d{2})\.pdf$", re.IGNORECASE)


class CorpusError(RuntimeError):
    pass


class DocumentCorpus:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self._docs: dict[str, DocumentRef] = {}
        self._load_manifest()

    # ----------------------------------------------------------------- manifest
    def _load_manifest(self) -> None:
        path = self.settings.manifest_path
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            self._docs = {d["doc_type"] + "_" + d["period"]: DocumentRef(**d) for d in data}

    def _save_manifest(self) -> None:
        path = self.settings.manifest_path
        path.parent.mkdir(parents=True, exist_ok=True)
        ordered = sorted(self._docs.values(), key=lambda d: (d.period, d.doc_type), reverse=True)
        path.write_text(json.dumps([d.model_dump() for d in ordered], indent=2), encoding="utf-8")

    # ----------------------------------------------------------------- queries
    def documents(self) -> list[DocumentRef]:
        return sorted(self._docs.values(), key=lambda d: (d.period, d.doc_type), reverse=True)

    def available_periods(self, doc_type: DocType) -> list[Period]:
        return sorted(
            {d.period_obj for d in self._docs.values() if d.doc_type == doc_type and d.status == "parsed"},
            reverse=True,
        )

    def latest_periods(self, n: int) -> list[Period]:
        """The n most recent quarters that have a parsed results filing or fact sheet."""
        periods = set(self.available_periods("results")) | set(self.available_periods("factsheet"))
        return sorted(periods, reverse=True)[:n]

    def get(self, doc_type: DocType, period: Period) -> DocumentRef | None:
        doc = self._docs.get(f"{doc_type}_{period.key}")
        return doc if doc and doc.status == "parsed" else None

    def pages(self, doc: DocumentRef) -> list[str]:
        if not doc.text_path:
            raise CorpusError(f"{doc.key} has no extracted text")
        return split_pages(Path(doc.text_path).read_text(encoding="utf-8"))

    def is_ready(self) -> bool:
        return bool(self.available_periods("transcript")) and bool(self.latest_periods(1))

    # ----------------------------------------------------------------- sync
    def sync(self, quarters: int = 3, refresh: bool = False) -> list[DocumentRef]:
        """Discover, download and parse documents for the latest `quarters` quarters."""
        discovered: list[DocumentRef] = []
        try:
            html = fetch_text(self.settings.screener_url, self.settings.http_timeout_s)
            discovered = parse_screener_page(html, self.settings.screener_url)
        except Exception as exc:
            logger.warning("Could not read screener.in (%s); using manual files only", exc)

        manual = self._manual_documents()
        wanted = self._select_latest(discovered + manual, quarters)
        for ref in wanted:
            existing = self._docs.get(ref.key)
            if existing and existing.status == "parsed" and not refresh and existing.url == ref.url:
                continue
            self._docs[ref.key] = self._materialise(ref)
        self._save_manifest()
        return self.documents()

    def _manual_documents(self) -> list[DocumentRef]:
        refs = []
        folder = self.settings.manual_dir
        if folder.exists():
            for f in folder.iterdir():
                m = _MANUAL_NAME.match(f.name)
                if m:
                    refs.append(
                        DocumentRef(doc_type=m.group(1).lower(), period=m.group(2), local_path=str(f),
                                    note="manual upload")
                    )
        return refs

    @staticmethod
    def _select_latest(refs: list[DocumentRef], quarters: int) -> list[DocumentRef]:
        """Keep the latest `quarters` periods per doc type. Manual files beat downloads."""
        by_key: dict[str, DocumentRef] = {}
        for ref in refs:
            if ref.key not in by_key or ref.note == "manual upload":
                by_key[ref.key] = ref
        selected = []
        for doc_type in ("results", "transcript", "factsheet"):
            of_type = sorted((r for r in by_key.values() if r.doc_type == doc_type),
                             key=lambda r: r.period, reverse=True)
            selected.extend(of_type[:quarters])
        return selected

    def _materialise(self, ref: DocumentRef) -> DocumentRef:
        ref = ref.model_copy()
        try:
            if ref.local_path is None:
                dest = self.settings.raw_dir / ref.doc_type / f"{ref.period}.pdf"
                download_pdf(ref.url, dest, self.settings.http_timeout_s)
                ref.local_path = str(dest)
            ref.status = "downloaded"
            pdf_path = Path(ref.local_path)
            ref.sha256 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
            pages = extract_pages(pdf_path)
            text = join_pages(pages)
            if len(text.strip()) < 200:
                raise CorpusError("PDF has almost no extractable text (install OCR extras?)")
            if ref.doc_type == "transcript":
                verdict = verify_period_in_text(text[:6000], ref.period_obj)
                if verdict is False:
                    ref.status = "skipped"
                    ref.note = f"Transcript text does not match {ref.label}; source listing looks wrong"
                    logger.warning("%s: %s", ref.key, ref.note)
                    return ref
            out = self.settings.processed_dir / f"{ref.key}.txt"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
            ref.text_path, ref.pages, ref.status = str(out), len(pages), "parsed"
            logger.info("Parsed %s (%s, %d pages)", ref.key, ref.label, len(pages))
        except (DownloadError, CorpusError, OSError, Exception) as exc:  # keep syncing other docs
            ref.status, ref.note = "failed", str(exc)[:300]
            logger.warning("Failed %s: %s", ref.key, exc)
        return ref

    def add_local_text(self, doc_type: DocType, period: Period, text: str, url: str | None = None) -> DocumentRef:
        """Register already-extracted text (used by tests and the demo seeder)."""
        out = self.settings.processed_dir / f"{doc_type}_{period.key}.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        ref = DocumentRef(doc_type=doc_type, period=period.key, url=url, text_path=str(out),
                          status="parsed", pages=len(split_pages(text)))
        self._docs[ref.key] = ref
        self._save_manifest()
        return ref

    def fingerprint(self) -> str:
        """Changes whenever the set of parsed documents changes (cache key for indexes)."""
        parts = sorted(f"{d.key}:{d.sha256 or d.text_path}" for d in self._docs.values() if d.status == "parsed")
        return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]
