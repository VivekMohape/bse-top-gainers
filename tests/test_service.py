import time
from contextlib import contextmanager
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from bse_gainers.config import Settings
from bse_gainers.errors import SourceBlockedError
from bse_gainers.service import IST, GainersService, is_market_open
from bse_gainers.web import create_app
from tests.test_parser import CCCL, KVTOYS, page


class ScriptedSource:
    """Returns or raises each scripted result in turn, repeating the last one."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = 0

    def fetch_html(self):
        self.calls += 1
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        return result

    @contextmanager
    def __call__(self, _settings):
        yield self


def wait_until(condition, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.01)
    pytest.fail("Condition was not met in time")


def test_page_and_api_serve_scraped_rows():
    source = ScriptedSource(page([CCCL, KVTOYS]))
    service = GainersService(Settings(), source)
    with TestClient(create_app(Settings(), service)) as client:
        wait_until(lambda: service.snapshot.gainers)
        body = client.get("/api/gainers").json()
        assert [g["security_code"] for g in body["gainers"]] == ["532902", "544641"]
        assert body["gainers"][0]["ltp"] == "10.50"
        assert "CCCL" in client.get("/").text


def test_page_views_do_not_trigger_scrapes():
    source = ScriptedSource(page([CCCL]))
    service = GainersService(Settings(), source)
    with TestClient(create_app(Settings(), service)) as client:
        wait_until(lambda: service.snapshot.gainers)
        for _ in range(20):
            client.get("/api/gainers")
            client.post("/api/refresh")
        assert source.calls == 1


def test_failed_refresh_keeps_last_good_rows_and_reports_the_error():
    source = ScriptedSource(page([CCCL]), SourceBlockedError("refused"))
    service = GainersService(Settings(), source)
    service.start()
    try:
        wait_until(lambda: service.snapshot.gainers)
        service._wake.set()
        wait_until(lambda: service.snapshot.error)
        assert service.snapshot.error == "refused"
        assert service.snapshot.gainers[0].symbol == "CCCL"
    finally:
        service.stop()


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        (datetime(2026, 12, 22, 9, 14, tzinfo=IST), False),
        (datetime(2026, 12, 22, 9, 15, tzinfo=IST), True),
        (datetime(2026, 12, 22, 15, 31, tzinfo=IST), False),
        (datetime(2026, 12, 20, 11, 0, tzinfo=IST), False),
    ],
)
def test_market_hours(moment, expected):
    assert is_market_open(moment) is expected


def test_source_url_survives_dotenv_with_its_dollar_signs(tmp_path, monkeypatch):
    monkeypatch.delenv("BSE_SOURCE_URL", raising=False)
    monkeypatch.setattr("bse_gainers.config.load_dotenv", _load_from(tmp_path))
    (tmp_path / ".env").write_text(
        "BSE_SOURCE_URL=https://www.bseindia.com/x?filter=gainer*all$all$\n"
    )
    assert Settings.from_env().source_url.endswith("gainer*all$all$")
    monkeypatch.delenv("BSE_SOURCE_URL", raising=False)


def _load_from(directory):
    from dotenv import load_dotenv

    return lambda **options: load_dotenv(directory / ".env", **options)
