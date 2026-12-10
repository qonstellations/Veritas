"""Paper portfolio, stress test, research run, shock diff, and simulation schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from veritas.schemas.debate import (
    CatalystBrief,
    ChairThesis,
    CitationVerificationReport,
    ForecastDirection,
    ForensicBrief,
    RedTeamAudit,
    RedTeamRuling,
    RunTelemetry,
)
from veritas.schemas.evidence import EvidenceChunk, SecurityFlag, ShockInput
from veritas.schemas.market import QuantSnapshot

PositionAction = Literal["ALLOCATE", "NO_TRADE"]


class PaperPosition(BaseModel):
    """Single paper-portfolio position sizing result."""

    ticker: str
    sector: str
    action: PositionAction
    weight: float = Field(ge=0.0, le=1.0)
    allocation_inr: float = Field(ge=0.0)
    rationale: str


class StressScenarioResult(BaseModel):
    """Deterministic adverse scenario impact on the paper portfolio."""

    scenario_name: str
    description: str
    portfolio_impact_pct: float
    portfolio_impact_inr: float
    breaches_drawdown_limit: bool


class PaperAllocation(BaseModel):
    """Bounded paper portfolio allocation with NO_TRADE reasons and stress tests."""

    capital_inr: float = Field(gt=0.0)
    positions: list[PaperPosition]
    cash_weight: float = Field(ge=0.0, le=1.0)
    cash_inr: float = Field(ge=0.0)
    no_trade_reasons: list[str] = Field(default_factory=list)
    max_single_position_cap: float = Field(gt=0.0, le=1.0)
    max_sector_cap: float = Field(gt=0.0, le=1.0)
    max_drawdown_limit: float = Field(gt=0.0, le=1.0)
    stress_tests: list[StressScenarioResult] = Field(default_factory=list)


class ResearchRunResult(BaseModel):
    """Complete end-to-end research output for a single ticker and as_of date."""

    run_id: str
    ticker: str
    as_of: date
    start_date: date | None = None
    total_sources_fetched: int | None = None
    quant_snapshot: QuantSnapshot
    evidence_chunks: list[EvidenceChunk]
    catalyst: CatalystBrief
    forensic: ForensicBrief
    red_team: RedTeamAudit
    chair: ChairThesis
    citation_report: CitationVerificationReport
    portfolio_allocation: PaperAllocation
    telemetry: RunTelemetry
    sim_cache_hit: bool = False


class ShockDiffResult(BaseModel):
    """Before/after diff generated when a judge injects a live Market Shock."""

    baseline_run_id: str
    shock_run_id: str
    injected_chunk: EvidenceChunk
    baseline_direction: ForecastDirection
    shocked_direction: ForecastDirection
    baseline_probability_pct: int
    shocked_probability_pct: int
    probability_delta_pct: int
    baseline_weight: float
    shocked_weight: float
    weight_delta: float
    newly_struck_claims: list[RedTeamRuling] = Field(default_factory=list)
    security_flags_triggered: list[SecurityFlag] = Field(default_factory=list)
    summary_explanation: str
    impact_explanation: str = ""
    added_points: list[str] = Field(default_factory=list)
    blocked_points: list[str] = Field(default_factory=list)
    cache_hit: bool = False
    baseline: ResearchRunResult
    shocked: ResearchRunResult


class SimulationPoint(BaseModel):
    """Single point-in-time evaluation snapshot in a historical simulation window."""

    as_of: date
    portfolio_nav: float
    nifty50_nav: float
    active_weight: float
    action: PositionAction
    probability_pct: int
    direction: ForecastDirection
    source: str


class SimulationResult(BaseModel):
    """Date-bounded [start_date, end_date] point-in-time backtest replay."""

    ticker: str
    start_date: date
    end_date: date
    initial_capital_inr: float
    final_portfolio_nav: float
    portfolio_return_pct: float
    nifty50_return_pct: float
    excess_return_pct: float
    max_drawdown_pct: float
    points: list[SimulationPoint]


class DemoPortfolioSnapshot(BaseModel):
    """Pre-computed multi-stock research, allocation, and backtest snapshot for instant load."""

    generated_at: datetime
    as_of: date
    start_date: date
    horizon_weeks: int = 4
    runs: list[ResearchRunResult] = Field(default_factory=list)
    allocation: PaperAllocation
    simulation: SimulationResult | None = None


class DemoShockCacheEntry(BaseModel):
    """Single pre-seeded Market Shock simulation keyed under sim_news:."""

    cache_key: str
    ticker: str
    start_date: date | None = None
    as_of: date
    horizon_weeks: int = 4
    model_id: str
    shock: ShockInput
    diff: ShockDiffResult


class DemoShockCacheSnapshot(BaseModel):
    """Committed pre-computed Market Shock cache entries hydrated into TTLCache on startup."""

    generated_at: datetime
    entries: list[DemoShockCacheEntry] = Field(default_factory=list)
