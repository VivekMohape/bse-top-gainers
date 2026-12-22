from decimal import Decimal

import pytest

from bse_gainers.errors import LayoutChangedError
from bse_gainers.parser import parse_gainers

HEADERS = ["Security Code", "Security Name", "Group", "LTP", "Chg", "% Chg"]
CCCL = ["532902", "CCCL", "B", "10.50", "1.75", "+20.00"]
KVTOYS = ["544641", "KVTOYS", "M", "262.90", "43.80", "+19.99"]


def page(rows, headers=HEADERS, prefix=""):
    def tr(cells, tag):
        return "<tr>" + "".join(f"<{tag}>{cell}</{tag}>" for cell in cells) + "</tr>"

    body = "".join(tr(row, "td") for row in rows)
    return f"<html><body>{prefix}<table>{tr(headers, 'th')}{body}</table></body></html>"


def test_reads_all_fields_as_exact_decimals():
    [gainer] = parse_gainers(page([CCCL])).gainers
    assert gainer.security_code == "532902"
    assert gainer.symbol == "CCCL"
    assert gainer.group == "B"
    assert gainer.ltp == Decimal("10.50")
    assert gainer.percent_change == Decimal("20.00")


def test_columns_are_found_by_header_not_position():
    order = [5, 1, 3, 0, 4, 2]
    html = page([[CCCL[i] for i in order]], headers=[HEADERS[i] for i in order])
    [gainer] = parse_gainers(html).gainers
    assert (gainer.security_code, gainer.ltp) == ("532902", Decimal("10.50"))


@pytest.mark.parametrize("label", ["% Change", "%Chg", "Chg %", "Change (%)"])
def test_accepts_percent_header_variants(label):
    assert parse_gainers(page([CCCL], headers=[*HEADERS[:5], label])).gainers


def test_indian_digit_grouping():
    row = ["500001", "BIG", "A", "1,25,000.00", "5,000.00", "4.17"]
    assert parse_gainers(page([row])).gainers[0].ltp == Decimal("125000.00")


def test_company_name_comes_from_the_quote_link_when_present():
    link = '<a href="/stock-share-price/krsnaa-diagnostics-ltd/krsnaa/543328/">KRSNAA</a>'
    row = ["543328", link, "B", "582.55", "76.45", "15.11"]
    [gainer] = parse_gainers(page([row])).gainers
    assert (gainer.symbol, gainer.company_name) == ("KRSNAA", "Krsnaa Diagnostics Ltd")


def test_company_name_ignores_a_link_for_a_different_security():
    link = '<a href="/stock-share-price/other-ltd/other/500001/">KRSNAA</a>'
    row = ["543328", link, "B", "582.55", "76.45", "15.11"]
    assert parse_gainers(page([row])).gainers[0].company_name == "KRSNAA"


def test_layout_table_wrapping_the_data_table_is_not_mistaken_for_it():
    html = f"<table><tr><td>{page([CCCL, KVTOYS])}</td></tr></table>"
    assert len(parse_gainers(html).gainers) == 2


def test_as_on_timestamp():
    html = page([CCCL], prefix="<p>As on 18 Dec 2026 | 16:00</p>")
    assert parse_gainers(html).as_on == "18 Dec 2026, 16:00"


def test_row_whose_percentage_contradicts_its_price_is_rejected():
    good = [[f"5000{i:02d}", f"S{i}", "A", "110.00", "10.00", "10.00"] for i in range(9)]
    misread = ["500099", "BAD", "A", "110.00", "10.00", "55.00"]
    result = parse_gainers(page([*good, misread]))
    assert len(result.gainers) == 9
    assert result.rejected_rows == 1


@pytest.mark.parametrize(
    ("rows", "headers"),
    [
        ([], HEADERS),
        ([CCCL], ["Code", "Name", "Group", "Price", "Chg", "Pct"]),
        ([["{{code}}", "{{name}}", "", "", "", ""]], HEADERS),
        ([["532902", "CCCL", "B", "10.50", "-1.75", "-14.29"]], HEADERS),
    ],
    ids=["empty", "unknown headers", "unrendered template", "losers view"],
)
def test_unusable_pages_fail_loudly(rows, headers):
    with pytest.raises(LayoutChangedError):
        parse_gainers(page(rows, headers))
