import logging
import sys


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        stream=sys.stdout,
        force=True,
    )
    # Quiet noisy libraries
    for noisy in ("httpx", "httpcore", "pdfminer", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
