"""Find TCS quarterly-result PDFs, earnings-call transcripts and fact sheets on screener.in.

Screener's company page has two places we care about:

* the *Quarterly Results* table, whose last row holds one "Raw PDF" link per
  quarter (``/company/source/quarter/<id>/<month>/<year>/``, which redirects to
  the BSE filing), and
* the *Documents -> Concalls* list, where each entry is dated with the month of
  the call and links to a Transcript and usually a PPT (TCS fact sheet).

Parsing is kept deliberately tolerant of markup changes: we key on link
targets and link text rather than on exact CSS paths.
"""

from __future__ import annotations

import logging
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.core.periods import Period, parse_month_year, period_for_concall_month
from app.ingestion.models import DocumentRef

logger = logging.getLogger(__name__)

_RESULT_LINK = re.compile(r"/company/source/quarter/\d+/(\d{1,2})/(\d{4})/?")
_MONTH_YEAR = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+(20\d\d)\b")


def parse_quarterly_result_links(soup: BeautifulSoup, base_url: str) -> list[DocumentRef]:
    refs: dict[str, DocumentRef] = {}
    for a in soup.find_all("a", href=True):
        m = _RESULT_LINK.search(a["href"])
        if not m:
            continue
        month, year = int(m.group(1)), int(m.group(2))
        try:
            period = Period(year, month)
        except ValueError:
            continue
        refs.setdefault(
            period.key,
            DocumentRef(doc_type="results", period=period.key, url=urljoin(base_url, a["href"])),
        )
    return list(refs.values())


def parse_concall_links(soup: BeautifulSoup, base_url: str) -> list[DocumentRef]:
    """Return transcript and fact-sheet refs. The first entry per quarter wins."""
    container = soup.find(class_=re.compile(r"\bconcalls\b")) or soup
    refs: dict[str, DocumentRef] = {}
    for li in container.find_all("li"):
        text = li.get_text(" ", strip=True)
        m = _MONTH_YEAR.search(text)
        if not m:
            continue
        try:
            year, month = parse_month_year(m.group(0))
        except (ValueError, KeyError):
            continue
        period = period_for_concall_month(year, month)
        for a in li.find_all("a", href=True):
            label = a.get_text(strip=True).lower()
            doc_type = "transcript" if label.startswith("transcript") else "factsheet" if label == "ppt" else None
            if doc_type is None:
                continue
            key = f"{doc_type}_{period.key}"
            if key in refs:
                logger.debug("Duplicate %s for %s ignored: %s", doc_type, period.label, a["href"])
                continue
            refs[key] = DocumentRef(doc_type=doc_type, period=period.key, url=urljoin(base_url, a["href"]))
    return list(refs.values())


def parse_screener_page(html: str, base_url: str) -> list[DocumentRef]:
    soup = BeautifulSoup(html, "lxml")
    refs = parse_quarterly_result_links(soup, base_url) + parse_concall_links(soup, base_url)
    logger.info("Screener listing: %d documents found", len(refs))
    return refs
