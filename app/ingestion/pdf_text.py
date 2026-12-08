"""PDF -> per-page text, with an optional OCR fallback for scanned pages."""

from __future__ import annotations

import logging
from pathlib import Path

import pdfplumber

logger = logging.getLogger(__name__)

PAGE_BREAK = "\n\f\n"


def _ocr_page(page) -> str:
    """OCR one page if pytesseract is installed; otherwise return ''."""
    try:
        import pytesseract  # optional dependency
    except ImportError:
        return ""
    try:
        image = page.to_image(resolution=250).original
        return pytesseract.image_to_string(image)
    except Exception as exc:  # pragma: no cover - depends on system tesseract
        logger.warning("OCR failed on page %s: %s", page.page_number, exc)
        return ""


def extract_pages(path: Path) -> list[str]:
    pages: list[str] = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text = page.extract_text(x_tolerance=1.5, y_tolerance=3) or ""
            if len(text.strip()) < 30:
                ocr = _ocr_page(page)
                if ocr:
                    logger.info("Used OCR for %s page %d", path.name, page.page_number)
                    text = ocr
            pages.append(text)
    return pages


def join_pages(pages: list[str]) -> str:
    return PAGE_BREAK.join(pages)


def split_pages(text: str) -> list[str]:
    return text.split(PAGE_BREAK)
