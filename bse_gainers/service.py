"""Background refresh loop and the snapshot it publishes.

Scraping is decoupled from serving. One worker thread owns the browser and refreshes on a
schedule; web requests only ever read the latest snapshot. Page views therefore cost BSE nothing,
and a slow or failed scrape never blocks a visitor.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, timezone
from typing import Protocol

from .browser import BrowserSession
from .config import Settings
from .errors import ScrapeError
from .parser import Gainer, parse_gainers

log = logging.getLogger(__name__)

IST = timezone(timedelta(hours=5, minutes=30), "IST")
_MARKET_OPEN, _MARKET_CLOSE = time(9, 15), time(15, 30)
_MAX_BACKOFF_SECONDS = 900
_MANUAL_REFRESH_COOLDOWN = timedelta(seconds=15)


class HtmlSource(Protocol):
    def fetch_html(self) -> str: ...


SourceFactory = Callable[[Settings], AbstractContextManager[HtmlSource]]


@dataclass(frozen=True)
class Snapshot:
    """Latest good data plus the latest error. Both can be present: stale data beats none."""

    gainers: tuple[Gainer, ...] = ()
    as_on: str | None = None
    scraped_at: datetime | None = None
    rejected_rows: int = 0
    error: str | None = None
    refreshing: bool = True


def is_market_open(now: datetime) -> bool:
    """Regular BSE equity hours. Exchange holidays are not modelled; the cost is extra polling."""
    local = now.astimezone(IST)
    return local.weekday() < 5 and _MARKET_OPEN <= local.time() <= _MARKET_CLOSE


class GainersService:
    def __init__(self, settings: Settings, source_factory: SourceFactory = BrowserSession) -> None:
        self._settings = settings
        self._source_factory = source_factory
        self._snapshot = Snapshot()
        self._last_attempt = datetime.min.replace(tzinfo=IST)
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="bse-scraper", daemon=True)

    @property
    def snapshot(self) -> Snapshot:
        # Snapshots are immutable and swapped by one assignment, so readers need no lock.
        return self._snapshot

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._wake.set()
        self._thread.join(timeout=10)

    def request_refresh(self) -> None:
        """Ask for an early refresh. Requests soon after the last attempt are ignored, so holding
        down the button cannot turn into a burst of traffic to BSE."""
        if datetime.now(IST) - self._last_attempt > _MANUAL_REFRESH_COOLDOWN:
            self._wake.set()

    def _run(self) -> None:
        failures = 0
        while not self._stopping.is_set():
            self._last_attempt = datetime.now(IST)
            try:
                with self._source_factory(self._settings) as source:
                    while not self._stopping.is_set():
                        self._refresh(source)
                        failures = 0
                        self._sleep(self._interval())
            except ScrapeError as error:
                failures += 1
                self._record_failure(str(error), failures)
            except Exception:
                failures += 1
                log.exception("Unexpected scraper failure")
                self._record_failure("Unexpected scraper failure; see the server log", failures)

    def _refresh(self, source: HtmlSource) -> None:
        self._last_attempt = datetime.now(IST)
        self._snapshot = replace(self._snapshot, refreshing=True)
        page = parse_gainers(source.fetch_html())
        self._snapshot = Snapshot(
            gainers=page.gainers,
            as_on=page.as_on,
            scraped_at=datetime.now(IST),
            rejected_rows=page.rejected_rows,
            refreshing=False,
        )
        log.info("Scraped %d gainers (%d rejected)", len(page.gainers), page.rejected_rows)

    def _record_failure(self, message: str, failures: int) -> None:
        """Leave the old data in place, then wait. The next attempt starts a fresh browser."""
        log.warning("Scrape failed (attempt %d): %s", failures, message)
        self._snapshot = replace(self._snapshot, error=message, refreshing=False)
        self._sleep(min(30 * 2 ** (failures - 1), _MAX_BACKOFF_SECONDS))

    def _interval(self) -> int:
        if is_market_open(datetime.now(IST)):
            return self._settings.refresh_open_seconds
        return self._settings.refresh_closed_seconds

    def _sleep(self, seconds: float) -> None:
        self._wake.wait(timeout=seconds)
        self._wake.clear()
