"""HTTP layer: one HTML page and the JSON endpoint it polls."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import Settings
from .service import IST, GainersService, Snapshot, is_market_open

_PACKAGE = Path(__file__).parent


def create_app(settings: Settings, service: GainersService | None = None) -> FastAPI:
    service = service or GainersService(settings)
    templates = Jinja2Templates(directory=_PACKAGE / "templates")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        service.start()
        yield
        service.stop()

    app = FastAPI(title="BSE Top Gainers", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=_PACKAGE / "static"), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        context = {
            "data": serialise(service.snapshot),
            "source_url": settings.source_url,
            "is_live_source": settings.is_live_source,
        }
        return templates.TemplateResponse(request, "index.html", context)

    @app.get("/api/gainers")
    def gainers() -> dict:
        return serialise(service.snapshot)

    @app.post("/api/refresh", status_code=202)
    def refresh() -> dict:
        service.request_refresh()
        return {"status": "accepted"}

    return app


def serialise(snapshot: Snapshot) -> dict:
    """Prices stay strings so the exact scraped decimals survive JSON."""
    return {
        "as_on": snapshot.as_on,
        "scraped_at": snapshot.scraped_at.isoformat() if snapshot.scraped_at else None,
        "market_open": is_market_open(datetime.now(IST)),
        "refreshing": snapshot.refreshing,
        "error": snapshot.error,
        "rejected_rows": snapshot.rejected_rows,
        "gainers": [
            {
                "security_code": g.security_code,
                "symbol": g.symbol,
                "company_name": g.company_name,
                "group": g.group,
                "ltp": str(g.ltp),
                "change": None if g.change is None else str(g.change),
                "percent_change": str(g.percent_change),
            }
            for g in snapshot.gainers
        ],
    }
