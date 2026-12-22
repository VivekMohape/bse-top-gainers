"""Loads the BSE page in a real browser and returns its HTML once the table has settled.

The scraper identifies itself as what it is: an ordinary automated browser. It does not patch
fingerprints, rotate proxies or solve challenges. If BSE refuses the request, that is reported.
"""

from __future__ import annotations

import logging
from types import TracebackType

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from .config import Settings
from .errors import ScrapeError, SourceBlockedError, SourceTimeoutError

log = logging.getLogger(__name__)

# Angular first renders the table shell, then fills rows over several digest cycles. Three things
# must hold before reading: the right headers exist, at least one row has a six-digit security
# code, and the table text is unchanged across consecutive polls. Waiting for "networkidle" would
# not work here because the page keeps polling for prices.
#
# "No Record Found" is a genuine answer, but the page may also show it briefly before the data
# arrives, so it has to hold for much longer.
_TABLE_SETTLED = """
({ rowPolls, emptyPolls }) => {
  const isRendered = (node) => node.getClientRects().length > 0;
  const tables = [...document.querySelectorAll('table')].filter(isRendered).filter((table) => {
    const text = table.innerText.toLowerCase();
    return text.includes('security code') && text.includes('ltp');
  });
  const table = tables.at(-1);
  if (!table) return false;

  const text = table.innerText;
  if (text.includes('{{')) return false;
  const hasRow = [...table.querySelectorAll('td')]
    .some((cell) => /^\\d{6}$/.test(cell.innerText.trim()));
  const isEmpty = !hasRow && document.body.innerText.toLowerCase().includes('no record found');
  if (!hasRow && !isEmpty) return false;

  const state = (window.__gainersPoll ??= { text: '', stable: 0 });
  state.stable = state.text === text ? state.stable + 1 : 0;
  state.text = text;
  return state.stable >= (isEmpty ? emptyPolls : rowPolls);
}
"""
# The Losers tab and unused rows can stay in the page while hidden. Mark them for the parser.
_MARK_HIDDEN = """
() => document.querySelectorAll('table, tr').forEach((node) =>
  node.toggleAttribute('data-hidden', node.getClientRects().length === 0))
"""
_POLL_INTERVAL_MS = 250
_STABLE_POLLS = {"rowPolls": 3, "emptyPolls": 24}
_UNNEEDED_RESOURCES = {"image", "media", "font"}


class BrowserSession:
    """One browser and one tab, reused across scrapes.

    Playwright's sync API is bound to the thread that created it, so an instance must be used from
    a single thread. The service gives it a dedicated worker.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._timeout_ms = settings.timeout_seconds * 1000

    def __enter__(self) -> BrowserSession:
        self._playwright = sync_playwright().start()
        try:
            channel = self._settings.browser_channel
            self._browser = self._playwright.chromium.launch(
                headless=self._settings.headless,
                channel=None if channel == "chromium" else channel,
            )
            context = self._browser.new_context(locale="en-IN", timezone_id="Asia/Kolkata")
            context.set_default_timeout(self._timeout_ms)
            context.route("**/*", _skip_heavy_resources)
            self._page = context.new_page()
        except PlaywrightError as error:
            self._playwright.stop()
            raise ScrapeError(_launch_advice(self._settings.browser_channel, error)) from error
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        try:
            self._browser.close()
        except PlaywrightError:
            log.debug("Browser was already closed", exc_info=True)
        self._playwright.stop()

    def fetch_html(self) -> str:
        try:
            response = self._page.goto(self._settings.source_url, wait_until="domcontentloaded")
            if response is not None and response.status in (401, 403, 429):
                raise SourceBlockedError(
                    f"BSE refused the browser (HTTP {response.status}). Run with "
                    "BSE_HEADLESS=false and BSE_BROWSER_CHANNEL=chrome from a normal network "
                    "connection; BSE often refuses cloud servers and VPNs."
                )
            if response is not None and response.status >= 400:
                raise ScrapeError(f"BSE answered with HTTP {response.status}")
            self._page.wait_for_function(
                _TABLE_SETTLED, arg=_STABLE_POLLS, polling=_POLL_INTERVAL_MS
            )
            self._page.evaluate(_MARK_HIDDEN)
            return self._page.content()
        except PlaywrightTimeout as error:
            raise SourceTimeoutError(self._timeout_message(self._page)) from error
        except PlaywrightError as error:
            raise ScrapeError(f"Browser error: {error.message.splitlines()[0]}") from error

    def _timeout_message(self, page: Page) -> str:
        return (
            f"The gainers table did not finish loading within {self._settings.timeout_seconds}s "
            f"(page title: {page.title()!r})"
        )


def _skip_heavy_resources(route) -> None:
    if route.request.resource_type in _UNNEEDED_RESOURCES:
        route.abort()
    else:
        route.continue_()


def _launch_advice(channel: str, error: PlaywrightError) -> str:
    first_line = error.message.splitlines()[0]
    if channel == "chromium":
        return (
            f"Could not start Chromium. Run: python -m playwright install chromium ({first_line})"
        )
    return (
        f"Could not start {channel}. Install it, or set BSE_BROWSER_CHANNEL=chromium ({first_line})"
    )
