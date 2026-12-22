"""Runtime settings, read once from the environment and an optional .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

DEFAULT_SOURCE_URL = (
    "https://www.bseindia.com/markets/equity/EQReports/mktwatchR.html?filter=gainer*all$all$"
)
_BROWSER_CHANNELS = {"chrome", "msedge", "chromium"}


@dataclass(frozen=True)
class Settings:
    source_url: str = DEFAULT_SOURCE_URL
    browser_channel: str = "chrome"
    headless: bool = False
    refresh_open_seconds: int = 60
    refresh_closed_seconds: int = 900
    timeout_seconds: int = 45
    host: str = "127.0.0.1"
    port: int = 8000

    def __post_init__(self) -> None:
        if self.browser_channel not in _BROWSER_CHANNELS:
            raise ValueError(f"BSE_BROWSER_CHANNEL must be one of {sorted(_BROWSER_CHANNELS)}")
        if min(self.refresh_open_seconds, self.refresh_closed_seconds) < 15:
            raise ValueError("Refresh intervals below 15 seconds put needless load on BSE")

    @property
    def is_live_source(self) -> bool:
        return self.source_url.startswith("https://www.bseindia.com/")

    @classmethod
    def from_env(cls) -> Settings:
        # interpolate=False: the BSE URL contains "$", which dotenv would otherwise expand.
        load_dotenv(interpolate=False)
        env = os.environ
        return cls(
            source_url=env.get("BSE_SOURCE_URL", cls.source_url),
            browser_channel=env.get("BSE_BROWSER_CHANNEL", cls.browser_channel).lower(),
            headless=env.get("BSE_HEADLESS", "false").strip().lower() in {"1", "true", "yes"},
            refresh_open_seconds=int(env.get("BSE_REFRESH_OPEN_SECONDS", cls.refresh_open_seconds)),
            refresh_closed_seconds=int(
                env.get("BSE_REFRESH_CLOSED_SECONDS", cls.refresh_closed_seconds)
            ),
            timeout_seconds=int(env.get("BSE_TIMEOUT_SECONDS", cls.timeout_seconds)),
            host=env.get("HOST", cls.host),
            port=int(env.get("PORT", cls.port)),
        )
