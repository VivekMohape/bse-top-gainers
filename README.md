# BSE top gainers

Reads the live Top Gainers (Equity) table from bseindia.com with a real browser and shows it on a web page that updates itself.

## Run it

Python 3.10 or later, and Google Chrome.

```
python -m venv .venv
.venv\Scripts\activate            # macOS and Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m bse_gainers
```

Open http://127.0.0.1:8000. A Chrome window opens as well: that is the scraper, so leave it running.

To scrape once and print the rows:

```
python -m bse_gainers --once
```

Settings are optional and listed in `.env.example`. If Chrome is not installed, run `python -m playwright install chromium` and set `BSE_BROWSER_CHANNEL=chromium`.

**To run it offline**, set `BSE_SOURCE_URL` to the `file://` address of `tests/fixtures/gainers_page.html`. The page then says it is showing sample data.

## How it works

```
browser.py  ->  parser.py  ->  service.py  ->  web.py
load, wait      find columns   keep latest     HTML page and
to settle       and validate   snapshot        /api/gainers
```

**Waiting.** BSE renders the table shell first and fills the rows in afterwards. The scraper reads only when the expected headers exist, a six-digit security code is present, no template placeholders remain, and the table text has stopped changing. Waiting for network idle would be unreliable on a page that can keep polling for prices.

**Extraction.** Columns are found by header text, not position. Each row's percentage is then recomputed from its price and change, and rejected if they disagree, so a shifted column cannot pass as data. If too many rows fail, or the table shows falling prices, the scrape is reported as failed.

**Serving.** One background thread owns the browser and refreshes every 60 seconds in market hours, and every 15 minutes otherwise. Page views read the latest snapshot and never cause traffic to BSE. If a refresh fails, the last good prices stay on screen with a clear notice.

**Company name.** The BSE table shows a short security name such as KRSNAA. When the row links to the company's quote page, the full name is taken from that link; otherwise the short name is shown.

## Bot protection

BSE's CDN refuses some automated and cloud traffic. The scraper uses an ordinary visible Chrome window, one tab, a modest refresh rate and increasing delays after failures. It does not disguise its fingerprint, rotate proxies or solve challenges. If BSE refuses the request, the page says so. For regular or commercial use, check BSE's terms and its licensed data feeds.

## Tests

```
pip install -r requirements-dev.txt
python -m playwright install chromium
pytest
```

The browser tests drive a real browser against local pages, including one whose rows arrive in batches. That fixture uses BSE's published column headers and 13 rows of its prices for 18 December 2026; its markup is a reconstruction. To skip the browser tests, run `pytest -m "not browser"`.

## Known limits

- Only rows present in the rendered table are read. If BSE paginates the list, later pages are not followed.
- Exchange holidays are not modelled, so on those days the page refreshes at the market-hours rate.
