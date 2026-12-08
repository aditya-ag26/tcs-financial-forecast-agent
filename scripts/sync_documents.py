"""Download and parse the latest TCS documents.

    python -m scripts.sync_documents --quarters 3 [--refresh]
"""

from __future__ import annotations

import argparse

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.ingestion.corpus import DocumentCorpus


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quarters", type=int, default=3)
    parser.add_argument("--refresh", action="store_true", help="re-download even if already parsed")
    args = parser.parse_args()

    configure_logging(get_settings().log_level)
    docs = DocumentCorpus().sync(quarters=args.quarters, refresh=args.refresh)

    print(f"\n{'document':<24}{'quarter':<10}{'status':<12}{'pages':<7}note")
    for d in docs:
        print(f"{d.key:<24}{d.label:<10}{d.status:<12}{str(d.pages or '-'):<7}{d.note or ''}")
    if not any(d.status == "parsed" and d.doc_type == "transcript" for d in docs):
        print("\nNo transcripts parsed. See README > Troubleshooting > 'Documents fail to download'.")


if __name__ == "__main__":
    main()
