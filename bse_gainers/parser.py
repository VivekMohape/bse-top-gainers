"""Turns rendered page HTML into validated Gainer records.

Kept free of any browser dependency so extraction can be tested against saved HTML. Columns are
located by header text, never by position, so a reordered or inserted column does not silently
shift prices into the wrong field.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup, Tag

from .errors import LayoutChangedError

# Header spellings after normalisation. BSE currently renders:
# Security Code | Security Name | Group | LTP | Chg | % Chg
HEADER_ALIASES: dict[str, frozenset[str]] = {
    "security_code": frozenset({"security code", "scrip code"}),
    "symbol": frozenset({"security name", "scrip name", "security", "company name"}),
    "group": frozenset({"group"}),
    "ltp": frozenset({"ltp", "last traded price", "current price"}),
    "change": frozenset({"chg", "change"}),
    "percent_change": frozenset({"% chg", "% change", "chg %", "change %"}),
}
REQUIRED_FIELDS = ("security_code", "symbol", "ltp", "percent_change")

_SECURITY_CODE = re.compile(r"\d{6}")
_NO_RECORDS = "no record found"
_AS_ON = re.compile(r"As on\s+(\d{1,2} \w{3} \d{2,4}\s*\|\s*\d{1,2}:\d{2})", re.IGNORECASE)
_QUOTE_LINK = re.compile(r"/stock-share-price/([^/]+)/[^/]+/(\d{6})", re.IGNORECASE)

# Published percentages are rounded to two decimals; tiny prices amplify that rounding.
_PERCENT_TOLERANCE = Decimal("0.15")
_MAX_REJECTED_SHARE = 0.2


@dataclass(frozen=True)
class Gainer:
    security_code: str
    symbol: str
    company_name: str
    group: str | None
    ltp: Decimal
    change: Decimal | None
    percent_change: Decimal


@dataclass(frozen=True)
class ParsedPage:
    gainers: tuple[Gainer, ...]
    as_on: str | None
    rejected_rows: int


def parse_gainers(html: str) -> ParsedPage:
    soup = BeautifulSoup(html, "lxml")
    for hidden in soup.select("[data-hidden]"):  # set by the browser on elements not on screen
        hidden.decompose()
    table, header_row, columns = _find_gainers_table(soup)

    gainers: dict[str, Gainer] = {}
    rejected = 0
    for row in _own_rows(table):
        if row is header_row:
            continue
        cells = _cells(row)
        # Pagers, spacers and footnotes span the table and never fill the mapped columns.
        if len(cells) <= max(columns.values()):
            continue
        gainer = _parse_row(cells, columns)
        if gainer is None:
            rejected += 1
        else:
            gainers.setdefault(gainer.security_code, gainer)

    page_text = soup.get_text(" ", strip=True)
    if gainers or rejected or _NO_RECORDS not in page_text.lower():
        _check_plausible(list(gainers.values()), rejected)
    as_on = _AS_ON.search(page_text)
    return ParsedPage(
        gainers=tuple(gainers.values()),
        as_on=re.sub(r"\s*\|\s*", ", ", as_on.group(1)) if as_on else None,
        rejected_rows=rejected,
    )


def _find_gainers_table(soup: BeautifulSoup) -> tuple[Tag, Tag, dict[str, int]]:
    for table in soup.find_all("table"):
        for row in _own_rows(table):
            columns = _map_columns(_cells(row))
            if all(field in columns for field in REQUIRED_FIELDS):
                return table, row, columns
    raise LayoutChangedError("No table with Security Code, Security Name, LTP and % Chg headers")


def _own_rows(table: Tag) -> list[Tag]:
    """Rows of this table only. BSE nests tables for layout, so inner rows must be excluded."""
    return [row for row in table.find_all("tr") if row.find_parent("table") is table]


def _cells(row: Tag) -> list[Tag]:
    return row.find_all(["td", "th"], recursive=False)


def _map_columns(cells: list[Tag]) -> dict[str, int]:
    columns: dict[str, int] = {}
    for index, cell in enumerate(cells):
        label = _text(cell).lower().replace("(%)", "%").rstrip(" *")
        label = re.sub(r"\s*%\s*", " % ", label).strip()
        for field, aliases in HEADER_ALIASES.items():
            if label in aliases:
                columns.setdefault(field, index)
    return columns


def _parse_row(cells: list[Tag], columns: dict[str, int]) -> Gainer | None:
    def value(field: str) -> str:
        return _text(cells[columns[field]]) if field in columns else ""

    code = value("security_code")
    symbol = value("symbol")
    ltp = _decimal(value("ltp"))
    percent = _decimal(value("percent_change"))
    change = _decimal(value("change"))
    if not _SECURITY_CODE.fullmatch(code) or not symbol or percent is None:
        return None
    if ltp is None or ltp <= 0:
        return None
    if change is not None and not _is_consistent(ltp, change, percent):
        return None
    return Gainer(
        security_code=code,
        symbol=symbol,
        company_name=_company_name(cells, code) or symbol,
        group=value("group") or None,
        ltp=ltp,
        change=change,
        percent_change=percent,
    )


def _is_consistent(ltp: Decimal, change: Decimal, percent: Decimal) -> bool:
    """Recompute the percentage from price and change; a mismatch means a misread row."""
    previous_close = ltp - change
    if previous_close <= 0:
        return False
    return abs(change / previous_close * 100 - percent) <= _PERCENT_TOLERANCE


def _company_name(cells: list[Tag], code: str) -> str | None:
    """Recover the full name from the quote link, since the table shows only the short symbol.

    Links look like /stock-share-price/krsnaa-diagnostics-ltd/krsnaa/543328/.
    """
    for cell in cells:
        for link in cell.find_all("a", href=True):
            match = _QUOTE_LINK.search(link["href"])
            if match and match.group(2) == code:
                return match.group(1).replace("-", " ").title()
    return None


def _check_plausible(gainers: list[Gainer], rejected: int) -> None:
    total = len(gainers) + rejected
    if not gainers:
        raise LayoutChangedError("The Top Gainers table has no readable rows")
    if rejected / total > _MAX_REJECTED_SHARE:
        raise LayoutChangedError(f"{rejected} of {total} rows failed validation")
    if any(gainer.percent_change < 0 for gainer in gainers):
        raise LayoutChangedError("The table contains falling prices, so it is not the gainers view")


def _text(cell: Tag) -> str:
    return " ".join(cell.get_text(" ", strip=True).split())


def _decimal(text: str) -> Decimal | None:
    try:
        value = Decimal(re.sub(r"[,%\s₹+]", "", text))
    except InvalidOperation:
        return None
    return value if value.is_finite() else None
