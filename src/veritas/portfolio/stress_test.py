"""Deterministic adverse stress testing for VERITAS paper portfolio allocations."""

from __future__ import annotations

from collections.abc import Mapping

from veritas.schemas.market import QuantSnapshot
from veritas.schemas.portfolio import (
    PaperAllocation,
    PaperPosition,
    StressScenarioResult,
)

_DEFAULT_ANNUALIZED_VOL = 20.0
_SELLOFF_SHOCK_BASE = -0.10
_GAP_DOWN_SHOCK = -0.20
_RATE_HIKE_FALLBACK_SHOCK = -0.040

_RATE_HIKE_SECTOR_SHOCKS: dict[str, float] = {
    "financials": -0.065,
    "industrials": -0.055,
    "telecom": -0.040,
    "energy": -0.035,
    "consumer staples": -0.020,
    "it services": -0.015,
    "healthcare": -0.015,
}


def _clean_zero(value: float) -> float:
    return 0.0 if value == 0.0 else value


def _lookup_quant(
    ticker: str,
    quant_by_ticker: Mapping[str, QuantSnapshot],
) -> QuantSnapshot | None:
    return quant_by_ticker.get(ticker) or quant_by_ticker.get(ticker.upper())


def _active_positions(allocation: PaperAllocation) -> list[PaperPosition]:
    return [
        pos
        for pos in allocation.positions
        if pos.action == "ALLOCATE" and pos.weight > 0.0
    ]


def _rate_hike_sector_shock(
    pos: PaperPosition,
    quant: QuantSnapshot | None,
) -> float:
    for candidate in (pos.sector, quant.sector if quant is not None else ""):
        key = candidate.strip().lower()
        if key in _RATE_HIKE_SECTOR_SHOCKS:
            return _RATE_HIKE_SECTOR_SHOCKS[key]
    return _RATE_HIKE_FALLBACK_SHOCK


def _build_scenario_result(
    scenario_name: str,
    description: str,
    portfolio_frac_impact: float,
    capital_inr: float,
    max_drawdown_limit: float,
) -> StressScenarioResult:
    impact_pct = _clean_zero(round(portfolio_frac_impact * 100.0, 2))
    impact_inr = _clean_zero(round(capital_inr * portfolio_frac_impact, 2))
    breaches = False if impact_pct == 0.0 else abs(impact_pct / 100.0) > max_drawdown_limit
    return StressScenarioResult(
        scenario_name=scenario_name,
        description=description,
        portfolio_impact_pct=impact_pct,
        portfolio_impact_inr=impact_inr,
        breaches_drawdown_limit=breaches,
    )


def run_stress_tests(
    allocation: PaperAllocation,
    quant_by_ticker: Mapping[str, QuantSnapshot],
    *,
    max_drawdown_limit: float = 0.10,
) -> list[StressScenarioResult]:
    """Run the deterministic 3-scenario adverse stress matrix on a paper allocation."""
    active = _active_positions(allocation)

    if not active:
        selloff_frac = 0.0
        rate_hike_frac = 0.0
        gap_down_frac = 0.0
        worst_desc = (
            "Worst single active ALLOCATE holding gaps down -20% while other holdings stay flat."
        )
    else:
        selloff_frac = 0.0
        rate_hike_frac = 0.0
        for pos in active:
            quant = _lookup_quant(pos.ticker, quant_by_ticker)
            vol = (
                (quant.price_metrics.annualized_volatility_30d or _DEFAULT_ANNUALIZED_VOL)
                if quant is not None
                else _DEFAULT_ANNUALIZED_VOL
            )
            beta_proxy = min(1.5, max(0.75, vol / 20.0))
            selloff_frac += pos.weight * (_SELLOFF_SHOCK_BASE * beta_proxy)
            rate_hike_frac += pos.weight * _rate_hike_sector_shock(pos, quant)

        worst_pos = max(active, key=lambda pos: pos.weight)
        gap_down_frac = _GAP_DOWN_SHOCK * worst_pos.weight
        worst_desc = (
            f"Worst single active ALLOCATE holding ({worst_pos.ticker}, "
            f"{worst_pos.weight:.1%} weight) gaps down -20% while other holdings stay flat."
        )

    return [
        _build_scenario_result(
            scenario_name="Nifty 50 -10% Broad Selloff",
            description=(
                "Broad Indian equity market drawdown scaled per position by "
                "30-day annualized volatility beta proxy (clamped to 0.75x-1.50x)."
            ),
            portfolio_frac_impact=selloff_frac,
            capital_inr=allocation.capital_inr,
            max_drawdown_limit=max_drawdown_limit,
        ),
        _build_scenario_result(
            scenario_name="RBI +50 bps Surprise Rate Hike",
            description=(
                "Unexpected monetary tightening applying sector-specific rate sensitivity "
                "shocks across active NSE equity holdings."
            ),
            portfolio_frac_impact=rate_hike_frac,
            capital_inr=allocation.capital_inr,
            max_drawdown_limit=max_drawdown_limit,
        ),
        _build_scenario_result(
            scenario_name="Single-Position -20% Gap Down",
            description=worst_desc,
            portfolio_frac_impact=gap_down_frac,
            capital_inr=allocation.capital_inr,
            max_drawdown_limit=max_drawdown_limit,
        ),
    ]


def attach_stress_tests(
    allocation: PaperAllocation,
    quant_by_ticker: Mapping[str, QuantSnapshot],
) -> PaperAllocation:
    """Return a copy of ``allocation`` populated with deterministic ``stress_tests``."""
    results = run_stress_tests(
        allocation,
        quant_by_ticker,
        max_drawdown_limit=allocation.max_drawdown_limit,
    )
    return allocation.model_copy(update={"stress_tests": results})
