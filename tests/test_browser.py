"""Runs the real browser path: navigation, wait strategy and extraction, against local pages."""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from bse_gainers.browser import BrowserSession
from bse_gainers.config import Settings
from bse_gainers.errors import SourceBlockedError, SourceTimeoutError
from bse_gainers.parser import parse_gainers

pytestmark = pytest.mark.browser
FIXTURE = Path(__file__).parent / "fixtures" / "gainers_page.html"


def fetch(url, timeout_seconds=15):
    settings = Settings(
        source_url=url, browser_channel="chromium", headless=True, timeout_seconds=timeout_seconds
    )
    with BrowserSession(settings) as browser:
        return browser.fetch_html()


@pytest.fixture
def serve():
    servers = []

    def start(status, body):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(status)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{server.server_port}/"

    yield start
    for server in servers:
        server.shutdown()


def test_waits_for_every_batch_of_rows():
    result = parse_gainers(fetch(FIXTURE.as_uri()))
    assert len(result.gainers) == 13
    assert result.rejected_rows == 0
    assert result.as_on == "18 Dec 2026, 16:00"


def test_refusal_is_reported_as_blocked(serve):
    with pytest.raises(SourceBlockedError):
        fetch(serve(403, "<title>Access Denied</title>"))


def test_table_that_never_fills_times_out(serve):
    shell = "<title>BSE</title><table><tr><th>Security Code</th><th>LTP</th></tr></table>"
    with pytest.raises(SourceTimeoutError, match="BSE"):
        fetch(serve(200, shell), timeout_seconds=2)


HEADERS = "".join(
    f"<th>{name}</th>"
    for name in ("Security Code", "Security Name", "Group", "LTP", "Chg", "% Chg")
)


def test_no_record_found_is_an_empty_list_not_a_failure(serve):
    body = f"<table><tr>{HEADERS}</tr></table><p>No Record Found</p>"
    assert parse_gainers(fetch(serve(200, body))).gainers == ()


def test_no_record_found_shown_while_loading_is_not_believed(serve):
    row = "<td>532902</td><td>CCCL</td><td>B</td><td>10.50</td><td>1.75</td><td>20.00</td>"
    body = f"""<table id="t"><tr>{HEADERS}</tr></table><p id="none">No Record Found</p>
    <script>setTimeout(() => {{ document.getElementById("none").remove();
    document.getElementById("t").insertRow().innerHTML = "{row}"; }}, 2500)</script>"""
    assert [g.symbol for g in parse_gainers(fetch(serve(200, body))).gainers] == ["CCCL"]
