"""HTTP helpers with retries and browser-like headers (BSE rejects bare clients)."""

from __future__ import annotations

import logging
from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/pdf,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


class DownloadError(RuntimeError):
    pass


def _headers_for(url: str) -> dict[str, str]:
    headers = dict(BROWSER_HEADERS)
    if "bseindia.com" in url:
        headers["Referer"] = "https://www.bseindia.com/"
    elif "screener.in" in url:
        headers["Referer"] = "https://www.screener.in/"
    return headers


@retry(
    retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, max=8),
    reraise=True,
)
def fetch_text(url: str, timeout: float) -> str:
    with httpx.Client(follow_redirects=True, timeout=timeout, headers=_headers_for(url)) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.text


@retry(
    retry=retry_if_exception_type(httpx.TransportError),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, max=8),
    reraise=True,
)
def download_pdf(url: str, dest: Path, timeout: float) -> Path:
    """Download `url` to `dest`, refusing anything that is not a PDF."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=timeout, headers=_headers_for(url)) as client:
        resp = client.get(url)
        if resp.status_code >= 400:
            raise DownloadError(f"HTTP {resp.status_code} for {url}")
        content = resp.content
    if not content.startswith(b"%PDF"):
        raise DownloadError(f"Not a PDF (got {resp.headers.get('content-type')}) from {url}")
    dest.write_bytes(content)
    logger.info("Downloaded %s (%d KB)", dest.name, len(content) // 1024)
    return dest
