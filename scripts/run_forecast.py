"""Run one forecast from the command line (no HTTP server) and print the JSON.

    python -m scripts.run_forecast --quarters 3 [--no-market] [--out forecast.json]

The run is still logged to MySQL, exactly like an API call.
"""

from __future__ import annotations

import argparse
import json
import sys

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.database import init_db
from app.schemas.api import ForecastRequest
from app.services.container import get_container
from app.services.forecast_service import ForecastError, run_forecast


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quarters", type=int, default=3)
    parser.add_argument("--task", default=None, help="override the default analytical task")
    parser.add_argument("--no-market", action="store_true")
    parser.add_argument("--out", default=None, help="write the JSON response to this file")
    args = parser.parse_args()

    configure_logging(get_settings().log_level)
    init_db()
    req = ForecastRequest(quarters=args.quarters, include_market_data=not args.no_market,
                          **({"task": args.task} if args.task else {}))
    try:
        resp = run_forecast(lambda: get_container().agent(), req, endpoint="cli")
        code = 0
    except ForecastError as err:
        resp, code = err.response, 1
    payload = json.dumps(resp.model_dump(mode="json"), indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(payload)
        print(f"Saved to {args.out} (request {resp.request_id}, status {resp.status})")
    else:
        print(payload)
    return code


if __name__ == "__main__":
    sys.exit(main())
