"""FastAPI application factory, REST endpoints, security headers, and SPA serving."""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from veritas.agents.llm import LLMConfigurationError, LLMInvocationError, LLMQuotaExceededError
from veritas.api.service import HealthStatus, VeritasService
from veritas.data.market_data import MarketDataUnavailableError
from veritas.data.shock_parser import ShockParseResult, parse_shock_source
from veritas.schemas.evidence import ShockInput
from veritas.schemas.market import StockOverview, WatchlistInstrument
from veritas.schemas.portfolio import (
    DemoPortfolioSnapshot,
    PaperAllocation,
    ResearchRunResult,
    ShockDiffResult,
    SimulationResult,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_FRONTEND_DIST = _REPO_ROOT / "frontend" / "dist"


class ResearchRunRequest(BaseModel):
    """Request body for running 4-agent research on a single NSE ticker."""

    ticker: str = Field(min_length=1, max_length=64)
    start_date: date | None = None
    as_of: date | None = None
    horizon_weeks: int = Field(default=4, ge=1, le=52)
    current_drawdown_pct: float = Field(default=0.0, ge=0.0, le=1.0)


class ShockRunRequest(BaseModel):
    """Request body for injecting a live Market Shock and computing before/after diff."""

    baseline_run_id: str | None = None
    ticker: str | None = Field(default=None, max_length=64)
    as_of: date | None = None
    horizon_weeks: int = Field(default=4, ge=1, le=52)
    current_drawdown_pct: float = Field(default=0.0, ge=0.0, le=1.0)
    shock: ShockInput


class ShockParseRequest(BaseModel):
    """Request body for parsing a link, uploaded document, or text into a draft Market Shock."""

    mode: Literal["url", "document", "text"]
    url: str | None = Field(default=None, max_length=2000)
    filename: str | None = Field(default=None, max_length=255)
    content_base64: str | None = Field(default=None, max_length=8_000_000)
    text: str | None = Field(default=None, max_length=100_000)


class PortfolioRebalanceRequest(BaseModel):
    """Request body for multi-ticker risk-bounded paper portfolio allocation."""

    tickers: list[str] | None = None
    as_of: date | None = None
    horizon_weeks: int = Field(default=4, ge=1, le=52)
    current_drawdown_pct: float = Field(default=0.0, ge=0.0, le=1.0)
    paper_capital_inr: float | None = Field(default=None, ge=10_000.0, le=100_000_000.0)
    max_single_position_weight: float | None = Field(default=None, ge=0.05, le=0.50)
    max_sector_weight: float | None = Field(default=None, ge=0.10, le=0.80)
    max_drawdown_limit: float | None = Field(default=None, ge=0.02, le=0.40)
    min_conviction_for_trade: int | None = Field(default=None, ge=45, le=85)


class SimulationRunRequest(BaseModel):
    """Request body for date-bounded [start_date, end_date] point-in-time replay."""

    ticker: str = Field(min_length=1, max_length=64)
    start_date: date
    end_date: date
    step_days: int = Field(default=7, ge=1, le=30)
    initial_capital_inr: float | None = Field(default=None, ge=10_000.0, le=100_000_000.0)


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def _upstream_overload_response(exc: LLMInvocationError, repo_url: str) -> JSONResponse | None:
    """Return structured 503 payload when upstream AI server hits temporary 5xx/capacity limits."""
    text = str(exc).lower()
    markers = (
        "503",
        "502",
        "504",
        "unavailable",
        "overloaded",
        "capacity",
        "connection error",
        "resourceexhausted",
        "resource_exhausted",
    )
    if not any(m in text for m in markers):
        return None
    return JSONResponse(
        status_code=503,
        headers={"Retry-After": "30"},
        content={
            "error_code": "AI_SERVICE_UNAVAILABLE",
            "message": (
                "The shared free-tier AI limit for this demo is currently reached or overloaded."
            ),
            "retry_after_seconds": 30,
            "repo_url": repo_url,
        },
    )


def create_app(
    service: VeritasService | None = None,
    *,
    frontend_dist: Path | None = None,
) -> FastAPI:
    """Create and configure the VERITAS FastAPI application."""
    veritas_service = service or VeritasService()
    dist_dir = frontend_dist or _DEFAULT_FRONTEND_DIST
    llm_semaphore = asyncio.Semaphore(1)

    application = FastAPI(
        title="VERITAS Research Desk API",
        version="0.1.0",
        description=(
            "Educational, read-only Indian-equity (NSE) adversarial research and "
            "paper-portfolio desk."
        ),
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    @application.middleware("http")
    async def add_security_headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @application.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        return _error_response(exc.status_code, "HTTP_ERROR", str(exc.detail))

    @application.exception_handler(LLMQuotaExceededError)
    async def quota_exception_handler(
        _request: Request, exc: LLMQuotaExceededError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(exc.retry_after_seconds)},
            content={
                "error_code": exc.error_code,
                "message": exc.message,
                "retry_after_seconds": exc.retry_after_seconds,
                "repo_url": veritas_service.settings.repo_url,
            },
        )

    @application.get("/api/health", response_model=HealthStatus)
    def get_health() -> HealthStatus:
        return veritas_service.health()

    @application.get("/api/demo/portfolio", response_model=DemoPortfolioSnapshot)
    def get_demo_portfolio() -> DemoPortfolioSnapshot:
        snapshot = veritas_service.get_demo_portfolio()
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Demo portfolio snapshot not found.")
        return snapshot

    @application.get("/api/watchlist", response_model=list[WatchlistInstrument])
    def get_watchlist() -> list[WatchlistInstrument]:
        return veritas_service.list_watchlist_instruments()

    @application.get("/api/instruments/search", response_model=list[WatchlistInstrument])
    def search_instruments(q: str = Query(default="", max_length=64)) -> list[WatchlistInstrument]:
        return veritas_service.search_instruments(q)

    @application.get("/api/stocks/{symbol}/overview", response_model=StockOverview)
    def get_stock_overview(symbol: str, as_of: date | None = None) -> StockOverview:
        try:
            return veritas_service.get_stock_overview(symbol, as_of=as_of)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except MarketDataUnavailableError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @application.post("/api/research/run", response_model=ResearchRunResult)
    async def post_research_run(payload: ResearchRunRequest) -> ResearchRunResult:
        try:
            cached = veritas_service.get_cached_research(
                payload.ticker,
                start_date=payload.start_date,
                as_of=payload.as_of,
                horizon_weeks=payload.horizon_weeks,
                current_drawdown_pct=payload.current_drawdown_pct,
            )
            if cached is not None:
                return cached
            async with llm_semaphore:
                return await run_in_threadpool(
                    veritas_service.run_research,
                    payload.ticker,
                    start_date=payload.start_date,
                    as_of=payload.as_of,
                    horizon_weeks=payload.horizon_weeks,
                    current_drawdown_pct=payload.current_drawdown_pct,
                )
        except LLMQuotaExceededError:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except MarketDataUnavailableError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except LLMConfigurationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except LLMInvocationError as exc:
            overload = _upstream_overload_response(exc, veritas_service.settings.repo_url)
            if overload is not None:
                return overload
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @application.post("/api/shock/parse", response_model=ShockParseResult)
    def post_shock_parse(payload: ShockParseRequest) -> ShockParseResult:
        try:
            return parse_shock_source(
                mode=payload.mode,
                url=payload.url,
                filename=payload.filename,
                content_base64=payload.content_base64,
                text=payload.text,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Failed to fetch link: {exc}") from exc

    @application.post("/api/research/shock", response_model=ShockDiffResult)
    async def post_research_shock(payload: ShockRunRequest) -> ShockDiffResult:
        try:
            cached = veritas_service.get_cached_shock(
                payload.shock,
                baseline_run_id=payload.baseline_run_id,
                ticker=payload.ticker,
                as_of=payload.as_of,
                horizon_weeks=payload.horizon_weeks,
                current_drawdown_pct=payload.current_drawdown_pct,
            )
            if cached is not None:
                return cached
            async with llm_semaphore:
                return await run_in_threadpool(
                    veritas_service.run_shock,
                    payload.shock,
                    baseline_run_id=payload.baseline_run_id,
                    ticker=payload.ticker,
                    as_of=payload.as_of,
                    horizon_weeks=payload.horizon_weeks,
                    current_drawdown_pct=payload.current_drawdown_pct,
                )
        except LLMQuotaExceededError:
            raise
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except MarketDataUnavailableError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except LLMConfigurationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except LLMInvocationError as exc:
            overload = _upstream_overload_response(exc, veritas_service.settings.repo_url)
            if overload is not None:
                return overload
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @application.post("/api/portfolio/rebalance", response_model=PaperAllocation)
    async def post_portfolio_rebalance(payload: PortfolioRebalanceRequest) -> PaperAllocation:
        try:
            async with llm_semaphore:
                return await run_in_threadpool(
                    veritas_service.rebalance_watchlist,
                    tickers=payload.tickers,
                    as_of=payload.as_of,
                    horizon_weeks=payload.horizon_weeks,
                    current_drawdown_pct=payload.current_drawdown_pct,
                    paper_capital_inr=payload.paper_capital_inr,
                    max_single_position_weight=payload.max_single_position_weight,
                    max_sector_weight=payload.max_sector_weight,
                    max_drawdown_limit=payload.max_drawdown_limit,
                    min_conviction_for_trade=payload.min_conviction_for_trade,
                )
        except LLMQuotaExceededError:
            raise
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except MarketDataUnavailableError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except LLMConfigurationError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except LLMInvocationError as exc:
            overload = _upstream_overload_response(exc, veritas_service.settings.repo_url)
            if overload is not None:
                return overload
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @application.post("/api/simulation/run", response_model=SimulationResult)
    def post_simulation_run(payload: SimulationRunRequest) -> SimulationResult:
        try:
            return veritas_service.run_simulation(
                ticker=payload.ticker,
                start_date=payload.start_date,
                end_date=payload.end_date,
                step_days=payload.step_days,
                initial_capital_inr=payload.initial_capital_inr,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except MarketDataUnavailableError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            application.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        index_file = (dist_dir / "index.html").resolve()

        @application.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(status_code=404, detail="API route not found")
            if full_path:
                candidate = (dist_dir / full_path).resolve()
                if candidate.is_relative_to(dist_dir.resolve()) and candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(index_file)

    return application


app = create_app()
