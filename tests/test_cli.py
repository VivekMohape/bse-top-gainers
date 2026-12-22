import sys
from contextlib import contextmanager

import pytest

from bse_gainers import __main__ as cli
from bse_gainers.errors import SourceBlockedError
from tests.test_parser import CCCL, page


def run_once(monkeypatch, result):
    class Source:
        def fetch_html(self):
            if isinstance(result, Exception):
                raise result
            return result

    @contextmanager
    def session(_settings):
        yield Source()

    monkeypatch.setattr(cli, "BrowserSession", session)
    monkeypatch.setattr(sys, "argv", ["bse_gainers", "--once"])
    return cli.main()


def test_once_prints_the_required_fields(monkeypatch, capsys):
    assert run_once(monkeypatch, page([CCCL])) == 0
    output = capsys.readouterr().out
    assert all(value in output for value in ("532902", "CCCL", "10.50", "20.00%"))


@pytest.mark.parametrize("result", [SourceBlockedError("refused"), "<p>nothing</p>"])
def test_once_reports_failure_with_an_exit_code(monkeypatch, capsys, result):
    assert run_once(monkeypatch, result) == 1
    assert "Error" in capsys.readouterr().err
