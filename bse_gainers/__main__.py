"""Entry point: python -m bse_gainers [--once]"""

from __future__ import annotations

import argparse
import logging
import sys

import uvicorn

from .browser import BrowserSession
from .config import Settings
from .errors import ScrapeError
from .parser import parse_gainers
from .web import create_app


def main() -> int:
    arguments = argparse.ArgumentParser(prog="bse_gainers", description=__doc__)
    arguments.add_argument(
        "--once", action="store_true", help="scrape once, print the rows and exit"
    )
    options = arguments.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()

    if options.once:
        return _scrape_once(settings)
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)
    return 0


def _scrape_once(settings: Settings) -> int:
    try:
        with BrowserSession(settings) as browser:
            page = parse_gainers(browser.fetch_html())
    except ScrapeError as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    print(f"As on {page.as_on or 'unknown'}: {len(page.gainers)} gainers")
    for g in page.gainers:
        print(f"{g.security_code}  {g.company_name:<36.36} {g.ltp:>12,} {g.percent_change:>8}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
