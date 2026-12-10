"""Application service layer orchestrating market data, evidence, debate, and portfolio."""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

from veritas.agents.debate import DebateOrchestrator
from veritas.agents.llm import LLMClient, OpenAILLMClient
from veritas.agents.shock import compute_shock_diff
from veritas.config import Settings, get_settings
from veritas.data.cache import TTLCache
from veritas.data.evidence import EvidenceStore, build_shock_chunk
from veritas.data.market_data import MarketDataService
from veritas.data.quant import compute_quant_snapshot
from veritas.data.upstox_client import ReadOnlyUpstoxClient
from veritas.data.watchlist import list_watchlist
from veritas.portfolio.allocator import (
    PortfolioCandidate,
    allocate_single_position,
    rebalance_portfolio,
)
from veritas.portfolio.simulator import run_point_in_time_simulation
from veritas.schemas.evidence import ShockInput
from veritas.schemas.market import StockOverview, WatchlistInstrument
from veritas.schemas.portfolio import (
    DemoPortfolioSnapshot,
    PaperAllocation,
    ResearchRunResult,
    ShockDiffResult,
    SimulationResult,
)
from veritas.security.sanitizer import sanitize_evidence_chunks

_MAX_RUN_HISTORY = 100
_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DEMO_SNAPSHOT_PATH = _REPO_ROOT / "data" / "demo_portfolio_snapshot.json"


class HealthStatus(BaseModel):
    """Non-sensitive service readiness and configuration status."""

    status: str = "ok"
    upstox_configured: bool
    llm_configured: bool
    groq_configured: bool
    llm_api_mode: str
    llm_base_url_configured: bool
    llm_analyst_model: str | None = None
    llm_chair_model: str | None = None
    llm_missing_fields: list[str] = Field(default_factory=list)
    live_network_enabled: bool
    watchlist_count: int
    cached_runs: int = Field(ge=0)
    demo_snapshot_available: bool = False
    repo_url: str = "https://github.com/qonstellations/Veritas"


class VeritasService:
    """Thread-safe facade coordinating all VERITAS research, shock, and portfolio flows."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        cache: TTLCache | None = None,
        upstox_client: ReadOnlyUpstoxClient | None = None,
        market_data_service: MarketDataService | None = None,
        evidence_store: EvidenceStore | None = None,
        llm_client: LLMClient | None = None,
        demo_snapshot_path: Path | str | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.cache = cache or TTLCache(self.settings.cache_db_path)
        self.demo_snapshot_path = (
            Path(demo_snapshot_path) if demo_snapshot_path else _DEFAULT_DEMO_SNAPSHOT_PATH
        )
        if upstox_client is not None:
            self.upstox_client = upstox_client
        else:
            token = (
                self.settings.upstox_access_token.get_secret_value()
                if self.settings.has_upstox_token() and self.settings.upstox_access_token
                else None
            )
            self.upstox_client = ReadOnlyUpstoxClient(access_token=token, cache=self.cache)

        self.market_data = market_data_service or MarketDataService(
            settings=self.settings,
            cache=self.cache,
            upstox_client=self.upstox_client,
        )
        self.evidence_store = evidence_store or EvidenceStore(
            settings=self.settings,
            cache=self.cache,
            upstox_client=self.upstox_client,
        )
        self._llm_client = llm_client
        self._lock = threading.Lock()
        self._runs: OrderedDict[str, ResearchRunResult] = OrderedDict()
        self._key_locks: dict[str, threading.Lock] = {}
        self._demo_cache: DemoPortfolioSnapshot | None = None

    def _get_orchestrator(self) -> DebateOrchestrator:
        if self._llm_client is None:
            self._llm_client = OpenAILLMClient(settings=self.settings)
        return DebateOrchestrator(llm_client=self._llm_client, settings=self.settings)

    def _store_run(self, result: ResearchRunResult) -> None:
        with self._lock:
            self._runs[result.run_id] = result
            self._runs.move_to_end(result.run_id)
            while len(self._runs) > _MAX_RUN_HISTORY:
                self._runs.popitem(last=False)

    def get_run(self, run_id: str) -> ResearchRunResult | None:
        with self._lock:
            return self._runs.get(run_id)

    def _get_key_lock(self, key: str) -> threading.Lock:
        with self._lock:
            lock = self._key_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._key_locks[key] = lock
            return lock

    @staticmethod
    def _research_cache_key(
        ticker: str,
        *,
        start_date: date | None,
        as_of: date,
        horizon_weeks: int,
        current_drawdown_pct: float,
    ) -> str:
        clean_sym = ticker.strip().upper().removesuffix(".NS")
        start_tag = start_date.isoformat() if start_date is not None else "default"
        return (
            f"research:{clean_sym}:{start_tag}:{as_of.isoformat()}:"
            f"h{horizon_weeks}:dd{round(current_drawdown_pct, 3)}"
        )

    def get_cached_research(
        self,
        ticker: str,
        *,
        start_date: date | None = None,
        as_of: date | None = None,
        horizon_weeks: int = 4,
        current_drawdown_pct: float = 0.0,
    ) -> ResearchRunResult | None:
        effective_as_of = as_of or date.today()
        cache_key = self._research_cache_key(
            ticker,
            start_date=start_date,
            as_of=effective_as_of,
            horizon_weeks=horizon_weeks,
            current_drawdown_pct=current_drawdown_pct,
        )
        raw = self.cache.get(cache_key)
        if not isinstance(raw, dict):
            return None
        try:
            cached = ResearchRunResult.model_validate(raw)
        except Exception:
            return None
        self._store_run(cached)
        return cached

    def get_demo_portfolio(self) -> DemoPortfolioSnapshot | None:
        """Load committed pre-computed demo snapshot and hydrate in-memory & TTL cache."""
        if not self.demo_snapshot_path.is_file():
            return None
        with self._lock:
            if self._demo_cache is not None:
                return self._demo_cache
        try:
            raw_text = self.demo_snapshot_path.read_text(encoding="utf-8")
            snapshot = DemoPortfolioSnapshot.model_validate_json(raw_text)
        except Exception:
            return None

        for run in snapshot.runs:
            self._store_run(run)
            cache_key = self._research_cache_key(
                run.ticker,
                start_date=run.start_date,
                as_of=run.as_of,
                horizon_weeks=run.chair.horizon_weeks,
                current_drawdown_pct=0.0,
            )
            if self.cache.get(cache_key) is None:
                self.cache.set(
                    cache_key,
                    run.model_dump(mode="json"),
                    ttl_seconds=self.settings.research_cache_ttl_seconds,
                )

        with self._lock:
            self._demo_cache = snapshot
        return snapshot

    def health(self) -> HealthStatus:
        with self._lock:
            cached_count = len(self._runs)
        missing = [] if self._llm_client is not None else self.settings.missing_llm_env_vars()
        llm_ready = self._llm_client is not None or len(missing) == 0
        return HealthStatus(
            status="ok",
            upstox_configured=self.settings.has_upstox_token(),
            llm_configured=llm_ready,
            groq_configured=llm_ready,
            llm_api_mode=self.settings.llm_api_mode,
            llm_base_url_configured=self.settings.resolved_llm_base_url() is not None,
            llm_analyst_model=self.settings.resolved_analyst_model(),
            llm_chair_model=self.settings.resolved_chair_model(),
            llm_missing_fields=missing,
            live_network_enabled=self.settings.enable_live_network,
            watchlist_count=len(list_watchlist()),
            cached_runs=cached_count,
            demo_snapshot_available=self.demo_snapshot_path.is_file(),
            repo_url=self.settings.repo_url,
        )

    def list_watchlist_instruments(self) -> list[WatchlistInstrument]:
        return list_watchlist()

    def search_instruments(self, query: str) -> list[WatchlistInstrument]:
        return self.market_data.search_nse_instruments(query)

    def get_stock_overview(self, symbol: str, *, as_of: date | None = None) -> StockOverview:
        return self.market_data.fetch_stock_overview(symbol, as_of=as_of)

    def run_research(
        self,
        ticker: str,
        *,
        start_date: date | None = None,
        as_of: date | None = None,
        horizon_weeks: int = 4,
        current_drawdown_pct: float = 0.0,
        use_cache: bool = True,
    ) -> ResearchRunResult:
        """Run full QuantSnapshot + EvidenceStore + 4-agent debate + bounded allocation."""
        effective_as_of = as_of or date.today()
        if start_date is not None and start_date > effective_as_of:
            raise ValueError(
                f"start_date ({start_date.isoformat()}) cannot be after "
                f"as_of ({effective_as_of.isoformat()})."
            )

        cache_key = self._research_cache_key(
            ticker,
            start_date=start_date,
            as_of=effective_as_of,
            horizon_weeks=horizon_weeks,
            current_drawdown_pct=current_drawdown_pct,
        )
        with self._get_key_lock(cache_key):
            if use_cache:
                cached = self.get_cached_research(
                    ticker,
                    start_date=start_date,
                    as_of=effective_as_of,
                    horizon_weeks=horizon_weeks,
                    current_drawdown_pct=current_drawdown_pct,
                )
                if cached is not None:
                    return cached

            candle_lookback = (
                max(160, (effective_as_of - start_date).days + 30)
                if start_date is not None
                else 160
            )
            bundle = self.market_data.fetch_stock_bundle(
                ticker,
                as_of=effective_as_of,
                lookback_days=candle_lookback,
            )
            quant = compute_quant_snapshot(
                ticker=bundle.instrument.ticker,
                instrument_key=bundle.instrument.instrument_key,
                sector=bundle.instrument.sector,
                as_of=effective_as_of,
                source=bundle.source,
                stock_candles=bundle.stock_candles,
                nifty_candles=bundle.nifty_candles,
                fundamentals=bundle.fundamentals,
                start_date=start_date,
            )
            evidence_bundle = self.evidence_store.load_evidence_bundle(
                bundle.instrument.ticker,
                as_of=effective_as_of,
                start_date=start_date,
            )
            chunks = evidence_bundle.chunks
            orchestrator = self._get_orchestrator()
            debate = orchestrator.run(quant, chunks, horizon_weeks=horizon_weeks)

            candidate = PortfolioCandidate(
                quant=quant,
                evidence_chunks=chunks,
                red_team=debate.red_team,
                chair=debate.chair,
                citation_report=debate.citation_report,
            )
            allocation = allocate_single_position(
                candidate,
                settings=self.settings,
                current_drawdown_pct=current_drawdown_pct,
            )

            result = ResearchRunResult(
                run_id=f"run-{uuid.uuid4().hex[:12]}",
                ticker=bundle.instrument.ticker,
                as_of=effective_as_of,
                start_date=start_date,
                total_sources_fetched=evidence_bundle.total_fetched,
                quant_snapshot=quant,
                evidence_chunks=chunks,
                catalyst=debate.catalyst,
                forensic=debate.forensic,
                red_team=debate.red_team,
                chair=debate.chair,
                citation_report=debate.citation_report,
                portfolio_allocation=allocation,
                telemetry=debate.telemetry,
            )
            self._store_run(result)
            if use_cache:
                self.cache.set(
                    cache_key,
                    result.model_dump(mode="json"),
                    ttl_seconds=self.settings.research_cache_ttl_seconds,
                )
            return result

    def run_shock(
        self,
        shock: ShockInput,
        *,
        baseline_run_id: str | None = None,
        ticker: str | None = None,
        as_of: date | None = None,
        horizon_weeks: int = 4,
        current_drawdown_pct: float = 0.0,
    ) -> ShockDiffResult:
        """Inject a live Market Shock into a baseline run and return the before/after diff."""
        if baseline_run_id is not None:
            baseline = self.get_run(baseline_run_id)
            if baseline is None:
                raise KeyError(f"Baseline run_id '{baseline_run_id}' not found.")
        else:
            if not ticker or not ticker.strip():
                raise ValueError("Either baseline_run_id or ticker must be provided.")
            baseline = self.run_research(
                ticker,
                as_of=as_of,
                horizon_weeks=horizon_weeks,
                current_drawdown_pct=current_drawdown_pct,
            )

        shocked_bundle = self.evidence_store.load_evidence_bundle(
            baseline.ticker,
            as_of=baseline.as_of,
            start_date=baseline.start_date,
            shock=shock,
        )
        shocked_chunks = shocked_bundle.chunks
        raw_injected = build_shock_chunk(baseline.ticker, shock, baseline.as_of)
        sanitized_injected = next(
            (c for c in shocked_chunks if c.chunk_id == raw_injected.chunk_id),
            sanitize_evidence_chunks([raw_injected])[0],
        )

        orchestrator = self._get_orchestrator()
        shocked_debate = orchestrator.run(
            baseline.quant_snapshot,
            shocked_chunks,
            horizon_weeks=horizon_weeks,
        )
        # If an untrusted rumour or prompt-injection event was flagged/rejected and zero surviving
        # claims rely on it, insulate the probability & direction strictly at baseline levels so
        # random LLM sampling jitter never causes non-zero odds drift on blocked attacks.
        surviving_ids = {
            r.claim_id for r in shocked_debate.red_team.rulings if r.status == "SURVIVED"
        }
        shock_survived = any(
            sanitized_injected.chunk_id in cl.cited_chunk_ids
            for cl in [*shocked_debate.catalyst.claims, *shocked_debate.forensic.claims]
            if cl.claim_id in surviving_ids
        )
        effective_chair = shocked_debate.chair
        if (
            bool(sanitized_injected.security_flags)
            or (sanitized_injected.source_tier == "tier_3_unverified" and not shock_survived)
        ):
            effective_chair = shocked_debate.chair.model_copy(
                update={
                    "probability_pct": baseline.chair.probability_pct,
                    "direction": baseline.chair.direction,
                    "qualitative_delta": baseline.chair.qualitative_delta,
                    "forecast_statement": baseline.chair.forecast_statement,
                }
            )

        candidate = PortfolioCandidate(
            quant=baseline.quant_snapshot,
            evidence_chunks=shocked_chunks,
            red_team=shocked_debate.red_team,
            chair=effective_chair,
            citation_report=shocked_debate.citation_report,
        )
        shocked_allocation = allocate_single_position(
            candidate,
            settings=self.settings,
            current_drawdown_pct=current_drawdown_pct,
        )

        shocked_result = ResearchRunResult(
            run_id=f"shock-{uuid.uuid4().hex[:12]}",
            ticker=baseline.ticker,
            as_of=baseline.as_of,
            start_date=baseline.start_date,
            total_sources_fetched=shocked_bundle.total_fetched,
            quant_snapshot=baseline.quant_snapshot,
            evidence_chunks=shocked_chunks,
            catalyst=shocked_debate.catalyst,
            forensic=shocked_debate.forensic,
            red_team=shocked_debate.red_team,
            chair=effective_chair,
            citation_report=shocked_debate.citation_report,
            portfolio_allocation=shocked_allocation,
            telemetry=shocked_debate.telemetry,
        )
        self._store_run(shocked_result)
        return compute_shock_diff(baseline, shocked_result, sanitized_injected)

    def rebalance_watchlist(
        self,
        *,
        tickers: Sequence[str] | None = None,
        as_of: date | None = None,
        horizon_weeks: int = 4,
        current_drawdown_pct: float = 0.0,
        paper_capital_inr: float | None = None,
        max_single_position_weight: float | None = None,
        max_sector_weight: float | None = None,
        max_drawdown_limit: float | None = None,
        min_conviction_for_trade: int | None = None,
    ) -> PaperAllocation:
        """Research selected tickers and build a cap-enforced multi-stock paper portfolio."""
        target_tickers = (
            [t.strip().upper() for t in tickers if t and t.strip()]
            if tickers
            else [inst.ticker for inst in list_watchlist()]
        )
        effective_as_of = as_of or date.today()
        settings_updates: dict[str, object] = {}
        if paper_capital_inr is not None:
            settings_updates["paper_capital_inr"] = paper_capital_inr
        if max_single_position_weight is not None:
            settings_updates["max_single_position_weight"] = max_single_position_weight
        if max_sector_weight is not None:
            settings_updates["max_sector_weight"] = max_sector_weight
        if max_drawdown_limit is not None:
            settings_updates["max_drawdown_circuit_breaker"] = max_drawdown_limit
        if min_conviction_for_trade is not None:
            settings_updates["min_conviction_for_trade"] = min_conviction_for_trade
        effective_settings = (
            self.settings.model_copy(update=settings_updates) if settings_updates else self.settings
        )

        candidates: list[PortfolioCandidate] = []
        for sym in target_tickers:
            run = self.run_research(
                sym,
                as_of=effective_as_of,
                horizon_weeks=horizon_weeks,
                current_drawdown_pct=current_drawdown_pct,
            )
            candidates.append(
                PortfolioCandidate(
                    quant=run.quant_snapshot,
                    evidence_chunks=run.evidence_chunks,
                    red_team=run.red_team,
                    chair=run.chair,
                    citation_report=run.citation_report,
                )
            )

        return rebalance_portfolio(
            candidates,
            settings=effective_settings,
            current_drawdown_pct=current_drawdown_pct,
        )

    def run_simulation(
        self,
        *,
        ticker: str,
        start_date: date,
        end_date: date,
        step_days: int = 7,
        initial_capital_inr: float | None = None,
    ) -> SimulationResult:
        """Run deterministic point-in-time historical simulation over [start_date, end_date]."""
        return run_point_in_time_simulation(
            ticker=ticker,
            start_date=start_date,
            end_date=end_date,
            market_data_service=self.market_data,
            evidence_store=self.evidence_store,
            step_days=step_days,
            initial_capital_inr=initial_capital_inr or self.settings.paper_capital_inr,
        )
