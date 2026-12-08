"""Speaker-aware chunking of earnings-call transcripts.

A chunk never mixes two speakers, so every excerpt can be attributed
("CFO said ..."). Long turns are split further with overlap. Repeated page
headers and footers are removed first, so they don't dominate the vectors.
"""

from __future__ import annotations

import re
from collections import Counter

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.periods import Period

_SPEAKER = re.compile(r"^\s*([A-Z][A-Za-z.'\- ]{1,40}?)\s*:\s+(.*)$")
_QA_START = re.compile(r"question[- ]and[- ]answer|q\s*&\s*a session|first question", re.IGNORECASE)
_PAGE_NO = re.compile(r"^\s*(page\s*)?\d+\s*(of\s*\d+)?\s*$", re.IGNORECASE)
_NOT_SPEAKERS = {"note", "disclaimer", "date", "time", "page", "source", "q", "a"}


def strip_boilerplate(pages: list[str]) -> str:
    """Drop lines repeated on many pages (headers/footers) and bare page numbers."""
    line_counts = Counter(
        ln.strip() for p in pages for ln in set(p.splitlines()) if ln.strip()
    )
    threshold = max(3, len(pages) // 2)
    kept = []
    for p in pages:
        for ln in p.splitlines():
            s = ln.strip()
            if not s or _PAGE_NO.match(s) or (line_counts[s] >= threshold and len(s) < 120):
                continue
            kept.append(s)
    return "\n".join(kept)


def split_turns(text: str) -> list[tuple[str, str, str]]:
    """Return (speaker, section, text) turns."""
    turns: list[tuple[str, str, list[str]]] = []
    speaker, section = "Unknown", "prepared_remarks"
    buf: list[str] = []
    for line in text.splitlines():
        if _QA_START.search(line):
            section = "q_and_a" if section == "prepared_remarks" and turns else section
        m = _SPEAKER.match(line)
        if m and m.group(1).strip().lower() not in _NOT_SPEAKERS and len(m.group(1).split()) <= 5:
            if buf:
                turns.append((speaker, section, buf))
            speaker, buf = m.group(1).strip(), [m.group(2)]
            if _QA_START.search(m.group(2)):
                section = "q_and_a"
        else:
            buf.append(line)
    if buf:
        turns.append((speaker, section, buf))
    return [(s, sec, " ".join(b).strip()) for s, sec, b in turns if " ".join(b).strip()]


def chunk_transcript(pages: list[str], period: Period, source: str | None,
                     chunk_size: int = 1200, overlap: int = 150) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=overlap)
    docs: list[Document] = []
    for speaker, section, text in split_turns(strip_boilerplate(pages)):
        if len(text) < 40:  # "Thank you." etc.
            continue
        for piece in splitter.split_text(text):
            chunk_id = f"{period.key}#{len(docs):03d}"
            docs.append(
                Document(
                    page_content=piece,
                    metadata={
                        "chunk_id": chunk_id,
                        "period": period.key,
                        "quarter": period.label,
                        "speaker": speaker,
                        "section": section,
                        "source": source,
                    },
                )
            )
    return docs
