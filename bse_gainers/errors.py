"""Failures the service reports to the user, each with a distinct cause and remedy."""


class ScrapeError(Exception):
    """Base class for an expected scraping failure."""


class SourceBlockedError(ScrapeError):
    """BSE refused the request."""


class SourceTimeoutError(ScrapeError):
    """The page or its table did not finish loading in time."""


class LayoutChangedError(ScrapeError):
    """The page loaded but no longer looks like the Top Gainers table."""
