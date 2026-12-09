"""Point-in-time historical simulation engine with strict <= as_of isolation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta

from veritas.data.evidence import EvidenceStore
from veritas.data.market_data import MarketDataService
from veritas.data.quant import compute_quant_snapshot
from veritas.schemas.debate import ForecastDirection
from veritas.schemas.evidence import EvidenceChunk
from veritas.schemas.market import QuantSnapshot
from veritas.schemas.portfolio import PositionAction, SimulationPoint, SimulationResult

PositionEvaluator = Callable[
    [QuantSnapshot, list[EvidenceChunk], float],
    tuple[float, PositionAction, int, ForecastDirection],
]

_POSITIVE_TERMS: tuple[str, ...] = (
    "growth",
    "beat",
    "surge",
    "expansion",
    "strong",
    "upgrade",
    "profit",
    "outperform",
    "stabilized",
    "healthy",
    "resilient",
    "improved",
)
_NEGATIVE_TERMS: tuple[str, ...] = (
    "decline",
    "drop",
    "miss",
    "fraud",
    "downgrade",
    "headwind",
    "rate hike",
    "tightening",
    "contraction",
    "loss",
    "pressure",
    "slowdown",
)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _evidence_sentiment_score(clean_chunks: list[EvidenceChunk]) -> float:
    net_hits = 0
    for chunk in clean_chunks:
        text = f"{chunk.title} {chunk.passage_text}".lower()
        pos_hits = sum(1 for term in _POSITIVE_TERMS if term in text)
        neg_hits = sum(1 for term in _NEGATIVE_TERMS if term in text)
        if pos_hits > neg_hits:
            net_hits += 1
        elif neg_hits > pos_hits:
            net_hits -= 1
    breadth_bonus = 2.0 if len(clean_chunks) >= 2 else 0.0
    return _clamp(net_hits * 2.5, -8.0, 8.0) + breadth_bonus


def default_pit_evaluator(
    quant: QuantSnapshot,
    chunks: list[EvidenceChunk],
    current_drawdown: float,
    *,
    max_weight: float = 0.20,
    min_conviction: int = 55,
    max_drawdown_limit: float = 0.10,
) -> tuple[float, PositionAction, int, ForecastDirection]:
    """Deterministic point-in-time evaluator combining quant momentum and clean evidence."""
    if current_drawdown >= max_drawdown_limit:
        return 0.0, "NO_TRADE", 50, "NO_TRADE"

    clean_chunks = [
        chunk
        for chunk in chunks
        if chunk.source_tier in ("tier_1_verified", "tier_2_media")
        and not chunk.security_flags
    ]
    if not clean_chunks:
        return 0.0, "NO_TRADE", 45, "NO_TRADE"

    score = 50.0
    pm = quant.price_metrics
    if pm.vs_nifty50_3m_pct is not None:
        score += _clamp(pm.vs_nifty50_3m_pct * 1.2, -12.0, 12.0)
    if pm.return_1m_pct is not None:
        score += _clamp(pm.return_1m_pct * 1.0, -10.0, 10.0)
    if pm.annualized_volatility_30d is not None and pm.annualized_volatility_30d > 35.0:
        score -= min(8.0, (pm.annualized_volatility_30d - 35.0) * 0.4)

    fund = quant.fundamentals
    if fund.revenue_growth_yoy_pct is not None:
        if fund.revenue_growth_yoy_pct >= 10.0:
            score += 4.0
        elif fund.revenue_growth_yoy_pct >= 5.0:
            score += 2.0
        elif fund.revenue_growth_yoy_pct < 0.0:
            score -= 3.0
    if fund.net_margin_pct is not None:
        if fund.net_margin_pct >= 12.0:
            score += 3.0
        elif fund.net_margin_pct < 5.0:
            score -= 3.0
    if fund.debt_to_equity is not None:
        if fund.debt_to_equity > 1.5:
            score -= 4.0
        elif fund.debt_to_equity <= 0.5:
            score += 2.0

    score += _evidence_sentiment_score(clean_chunks)
    probability_pct = int(round(_clamp(score, 25.0, 85.0)))

    if probability_pct >= min_conviction:
        conviction_ratio = (probability_pct - min_conviction) / max(1, 85 - min_conviction)
        raw_weight = 0.08 + (max_weight - 0.08) * conviction_ratio
        vol = pm.annualized_volatility_30d or 20.0
        if vol > 25.0:
            raw_weight *= min(1.0, 25.0 / vol)
        weight = round(min(max_weight, max(0.01, raw_weight)), 4)
        return weight, "ALLOCATE", probability_pct, "OUTPERFORM"

    if probability_pct <= 40:
        return 0.0, "NO_TRADE", probability_pct, "UNDERPERFORM"
    return 0.0, "NO_TRADE", probability_pct, "NEUTRAL"


def _build_step_dates(start_date: date, end_date: date, step_days: int) -> list[date]:
    dates: list[date] = []
    current = start_date
    delta = timedelta(days=step_days)
    while current <= end_date:
        dates.append(current)
        current += delta
    if dates[-1] < end_date:
        dates.append(end_date)
    return dates


def run_point_in_time_simulation(
    ticker: str,
    start_date: date,
    end_date: date,
    market_data_service: MarketDataService,
    evidence_store: EvidenceStore,
    step_days: int = 7,
    initial_capital_inr: float = 1_000_000.0,
    position_evaluator: PositionEvaluator | None = None,
) -> SimulationResult:
    """Replay point-in-time decisions over ``[start_date, end_date]`` with zero look-ahead."""
    clean_ticker = ticker.strip().upper().removesuffix(".NS")
    if not clean_ticker:
        raise ValueError("ticker must not be empty")
    if start_date > end_date:
        raise ValueError(
            f"start_date ({start_date.isoformat()}) must be on or before "
            f"end_date ({end_date.isoformat()})."
        )
    if step_days < 1:
        raise ValueError("step_days must be >= 1")
    if initial_capital_inr <= 0.0:
        raise ValueError("initial_capital_inr must be > 0")

    evaluator = position_evaluator or default_pit_evaluator
    step_dates = _build_step_dates(start_date, end_date, step_days)

    portfolio_nav = float(initial_capital_inr)
    nifty50_nav = float(initial_capital_inr)
    peak_nav = portfolio_nav
    max_drawdown = 0.0

    prev_stock_close: float | None = None
    prev_nifty_close: float | None = None
    prev_weight = 0.0
    points: list[SimulationPoint] = []

    for step_date in step_dates:
        bundle = market_data_service.fetch_stock_bundle(clean_ticker, as_of=step_date)
        quant = compute_quant_snapshot(
            ticker=bundle.instrument.ticker,
            instrument_key=bundle.instrument.instrument_key,
            sector=bundle.instrument.sector,
            as_of=step_date,
            source=bundle.source,
            stock_candles=bundle.stock_candles,
            nifty_candles=bundle.nifty_candles,
            fundamentals=bundle.fundamentals,
        )
        chunks = evidence_store.load_evidence(bundle.instrument.ticker, as_of=step_date)

        cur_stock_close = bundle.stock_candles[-1].close
        cur_nifty_close = (
            bundle.nifty_candles[-1].close if bundle.nifty_candles else cur_stock_close
        )

        if prev_stock_close is not None and prev_nifty_close is not None:
            stock_ret = (
                (cur_stock_close / prev_stock_close) - 1.0
                if prev_stock_close > 0.0
                else 0.0
            )
            nifty_ret = (
                (cur_nifty_close / prev_nifty_close) - 1.0
                if prev_nifty_close > 0.0
                else 0.0
            )
            portfolio_nav *= 1.0 + (prev_weight * stock_ret)
            nifty50_nav *= 1.0 + nifty_ret

            peak_nav = max(peak_nav, portfolio_nav)
            current_drawdown = (
                max(0.0, (peak_nav - portfolio_nav) / peak_nav)
                if peak_nav > 0.0
                else 0.0
            )
            max_drawdown = max(max_drawdown, current_drawdown)
        else:
            current_drawdown = 0.0

        raw_weight, action, probability_pct, direction = evaluator(
            quant,
            chunks,
            current_drawdown,
        )
        active_weight = (
            0.0
            if action == "NO_TRADE"
            else round(max(0.0, min(1.0, float(raw_weight))), 4)
        )

        points.append(
            SimulationPoint(
                as_of=step_date,
                portfolio_nav=round(portfolio_nav, 2),
                nifty50_nav=round(nifty50_nav, 2),
                active_weight=active_weight,
                action=action,
                probability_pct=probability_pct,
                direction=direction,
                source=bundle.source,
            )
        )

        prev_stock_close = cur_stock_close
        prev_nifty_close = cur_nifty_close
        prev_weight = active_weight

    final_nav = round(portfolio_nav, 2)
    port_ret_pct = round(((portfolio_nav / initial_capital_inr) - 1.0) * 100.0, 2)
    nifty_ret_pct = round(((nifty50_nav / initial_capital_inr) - 1.0) * 100.0, 2)
    excess_ret_pct = round(port_ret_pct - nifty_ret_pct, 2)
    max_drawdown_pct = round(max_drawdown * 100.0, 2)

    return SimulationResult(
        ticker=bundle.instrument.ticker,
        start_date=start_date,
        end_date=end_date,
        initial_capital_inr=initial_capital_inr,
        final_portfolio_nav=final_nav,
        portfolio_return_pct=port_ret_pct,
        nifty50_return_pct=nifty_ret_pct,
        excess_return_pct=excess_ret_pct,
        max_drawdown_pct=max_drawdown_pct,
        points=points,
    )
