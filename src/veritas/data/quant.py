"""Deterministic quantitative snapshot and candle normalization calculations."""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import date
from typing import Any

from veritas.schemas.market import (
    CandleBar,
    Fundamentals,
    MarketDataSource,
    PriceMetrics,
    QuantSnapshot,
)

_TRADING_DAYS_1M = 21
_TRADING_DAYS_3M = 63
_VOLATILITY_RETURNS_WINDOW = 30
_VOLUME_LOOKBACK_BARS = 20
_ANNUALIZATION_TRADING_DAYS = 252


def filter_and_sort_candles(candles: Sequence[CandleBar], as_of: date) -> list[CandleBar]:
    """Filter candles to ``bar.date <= as_of``, deduplicate by date, and sort ascending."""
    by_date: dict[date, CandleBar] = {}
    for bar in candles:
        if bar.date <= as_of:
            # Keep the latest entry in sequence order when duplicate dates appear.
            by_date[bar.date] = bar
    return [by_date[bar_date] for bar_date in sorted(by_date)]


def _compute_trailing_return_pct(
    candles: Sequence[CandleBar],
    trading_days: int,
) -> float | None:
    """Compute rounded percentage return over ``trading_days`` intervals if available."""
    required_bars = trading_days + 1
    if len(candles) < required_bars:
        return None
    base_close = candles[-required_bars].close
    if base_close <= 0:
        return None
    return round(((candles[-1].close / base_close) - 1.0) * 100.0, 2)


def _compute_annualized_volatility_30d(candles: Sequence[CandleBar]) -> float | None:
    """Compute 30-day annualized sample volatility (%) from daily simple returns."""
    required_bars = _VOLATILITY_RETURNS_WINDOW + 1
    if len(candles) < required_bars:
        return None
    window = candles[-required_bars:]
    daily_returns: list[float] = []
    for idx in range(1, len(window)):
        prev_close = window[idx - 1].close
        if prev_close <= 0:
            return None
        daily_returns.append((window[idx].close / prev_close) - 1.0)
    return round(
        statistics.stdev(daily_returns) * math.sqrt(_ANNUALIZATION_TRADING_DAYS) * 100.0,
        2,
    )


def _compute_volume_ratio_20d(candles: Sequence[CandleBar]) -> float | None:
    """Compute latest volume divided by the mean volume of the preceding 20 bars."""
    required_bars = _VOLUME_LOOKBACK_BARS + 1
    if len(candles) < required_bars:
        return None
    mean_prev_volume = statistics.fmean(
        bar.volume for bar in candles[-required_bars:-1]
    )
    if mean_prev_volume <= 0:
        return None
    return round(candles[-1].volume / mean_prev_volume, 2)


def _guard_fundamentals(fundamentals: Fundamentals | None, as_of: date) -> Fundamentals:
    """Enforce point-in-time boundary on fundamentals so future periods never leak."""
    if fundamentals is None:
        return Fundamentals()
    if fundamentals.period_ended is not None and fundamentals.period_ended > as_of:
        return Fundamentals()
    return fundamentals.model_copy()


def _compute_window_return_pct(
    candles: Sequence[CandleBar],
    start_date: date,
) -> float | None:
    """Compute percentage return from anchor close around ``start_date`` to latest candle."""
    if len(candles) < 2:
        return None
    prior_or_on = [bar for bar in candles[:-1] if bar.date <= start_date]
    anchor = prior_or_on[-1] if prior_or_on else candles[0]
    if anchor.date >= candles[-1].date or anchor.close <= 0:
        return None
    return round(((candles[-1].close / anchor.close) - 1.0) * 100.0, 2)


def compute_quant_snapshot(
    ticker: str,
    instrument_key: str,
    sector: str,
    as_of: date,
    source: MarketDataSource,
    stock_candles: Sequence[CandleBar],
    nifty_candles: Sequence[CandleBar] | None = None,
    fundamentals: Fundamentals | None = None,
    *,
    start_date: date | None = None,
) -> QuantSnapshot:
    """Compute a deterministic point-in-time QuantSnapshot from OHLCV and fundamentals."""
    filtered_stock = filter_and_sort_candles(stock_candles, as_of)
    if not filtered_stock:
        raise ValueError(
            f"No stock candles available for {ticker} on or before {as_of.isoformat()}."
        )

    return_1m_pct = _compute_trailing_return_pct(filtered_stock, _TRADING_DAYS_1M)
    return_3m_pct = _compute_trailing_return_pct(filtered_stock, _TRADING_DAYS_3M)

    effective_start = min(start_date, as_of) if start_date is not None else None
    window_return_pct = (
        _compute_window_return_pct(filtered_stock, effective_start)
        if effective_start is not None
        else None
    )

    vs_nifty50_3m_pct: float | None = None
    vs_nifty50_window_pct: float | None = None
    if nifty_candles is not None:
        filtered_nifty = filter_and_sort_candles(nifty_candles, as_of)
        if return_3m_pct is not None:
            nifty_3m_pct = _compute_trailing_return_pct(filtered_nifty, _TRADING_DAYS_3M)
            if nifty_3m_pct is not None:
                vs_nifty50_3m_pct = round(return_3m_pct - nifty_3m_pct, 2)
        if effective_start is not None and window_return_pct is not None:
            nifty_win_pct = _compute_window_return_pct(filtered_nifty, effective_start)
            if nifty_win_pct is not None:
                vs_nifty50_window_pct = round(window_return_pct - nifty_win_pct, 2)

    price_metrics = PriceMetrics(
        last_close=round(filtered_stock[-1].close, 2),
        return_1m_pct=return_1m_pct,
        return_3m_pct=return_3m_pct,
        vs_nifty50_3m_pct=vs_nifty50_3m_pct,
        annualized_volatility_30d=_compute_annualized_volatility_30d(filtered_stock),
        volume_ratio_20d=_compute_volume_ratio_20d(filtered_stock),
        window_start=effective_start,
        window_return_pct=window_return_pct,
        vs_nifty50_window_pct=vs_nifty50_window_pct,
    )

    return QuantSnapshot(
        ticker=ticker,
        instrument_key=instrument_key,
        sector=sector,
        as_of=as_of,
        source=source,
        price_metrics=price_metrics,
        fundamentals=_guard_fundamentals(fundamentals, as_of),
    )


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def compute_quant_baseline(quant_snapshot: QuantSnapshot) -> dict[str, Any]:
    """Compute a transparent deterministic conviction baseline in [30, 72] centered at 50."""
    pm = quant_snapshot.price_metrics
    fund = quant_snapshot.fundamentals

    # 1. Window-aware relative strength vs. Nifty 50 (fallback to 3M when no explicit window).
    rel_3m = (
        _clamp(pm.vs_nifty50_3m_pct * 0.9, -12.0, 12.0)
        if pm.vs_nifty50_3m_pct is not None
        else None
    )
    rel_strength = 0.0
    if pm.window_start is not None and pm.vs_nifty50_window_pct is not None:
        window_days = max(1, (quant_snapshot.as_of - pm.window_start).days)
        if window_days > 110:
            win_score = _clamp(pm.vs_nifty50_window_pct * 0.55, -14.0, 14.0)
            blended = (win_score * 0.7 + rel_3m * 0.3) if rel_3m is not None else win_score
            rel_strength = round(_clamp(blended, -14.0, 14.0), 2)
        elif window_days <= 45:
            win_score = _clamp(pm.vs_nifty50_window_pct * 1.1, -12.0, 12.0)
            blended = (win_score * 0.65 + rel_3m * 0.35) if rel_3m is not None else win_score
            rel_strength = round(_clamp(blended, -12.0, 12.0), 2)
        else:
            win_score = _clamp(pm.vs_nifty50_window_pct * 0.9, -12.0, 12.0)
            blended = (win_score * 0.55 + rel_3m * 0.45) if rel_3m is not None else win_score
            rel_strength = round(_clamp(blended, -12.0, 12.0), 2)
    elif rel_3m is not None:
        rel_strength = round(rel_3m, 2)

    # 2. Recent 1M momentum (blended gently with window return if long horizon), clamped [-6, +6].
    if pm.return_1m_pct is not None:
        momentum_raw = _clamp(pm.return_1m_pct * 0.6, -6.0, 6.0)
        if (
            pm.window_start is not None
            and pm.window_return_pct is not None
            and (quant_snapshot.as_of - pm.window_start).days > 110
        ):
            long_mom = _clamp(pm.window_return_pct * 0.25, -6.0, 6.0)
            momentum_raw = momentum_raw * 0.65 + long_mom * 0.35
        vol = pm.annualized_volatility_30d
        if vol is not None and vol > 38.0:
            damper = max(0.45, 38.0 / vol)
            momentum_raw *= damper
        momentum_1m = round(momentum_raw, 2)
    else:
        momentum_1m = 0.0

    # 3. Fundamentals quality (missing values contribute 0), clamped [-8, +8].
    fund_raw = 0.0
    if fund.revenue_growth_yoy_pct is not None:
        rev = fund.revenue_growth_yoy_pct
        if rev >= 15.0:
            fund_raw += 4.0
        elif rev >= 8.0:
            fund_raw += 2.5
        elif rev >= 3.0:
            fund_raw += 1.0
        elif rev < 0.0:
            fund_raw -= 4.0
        else:
            fund_raw -= 1.0

    if fund.net_margin_pct is not None:
        margin = fund.net_margin_pct
        if margin >= 15.0:
            fund_raw += 3.0
        elif margin >= 8.0:
            fund_raw += 1.5
        elif margin < 0.0:
            fund_raw -= 4.0
        elif margin < 4.0:
            fund_raw -= 1.5

    if fund.debt_to_equity is not None:
        de = fund.debt_to_equity
        if de <= 0.4:
            fund_raw += 1.5
        elif de <= 1.0:
            fund_raw += 0.5
        elif de > 2.0:
            fund_raw -= 3.5
        elif de > 1.2:
            fund_raw -= 1.5

    fundamentals_quality = round(_clamp(fund_raw, -8.0, 8.0), 2)

    # 4. Valuation sanity: penalize stretched P/E with weak growth, mild boost for GARP.
    val_raw = 0.0
    if fund.pe_ratio is not None:
        pe = fund.pe_ratio
        growth = fund.revenue_growth_yoy_pct
        if pe <= 0.0:
            val_raw = -3.0
        elif pe > 55.0 and (growth is None or growth < 15.0):
            val_raw = -4.0
        elif pe > 40.0 and (growth is None or growth < 10.0):
            val_raw = -2.5
        elif pe > 30.0 and growth is not None and growth < 5.0:
            val_raw = -1.5
        elif 8.0 <= pe <= 25.0 and growth is not None and growth >= 12.0:
            val_raw = 3.5
        elif 8.0 <= pe <= 28.0 and growth is not None and growth >= 5.0:
            val_raw = 2.0
        elif pe < 10.0 and growth is not None and growth > 0.0:
            val_raw = 2.0

    valuation_sanity = round(_clamp(val_raw, -4.0, 4.0), 2)

    raw_total = round(
        50.0 + rel_strength + momentum_1m + fundamentals_quality + valuation_sanity,
        2,
    )
    quant_baseline_pct = int(round(_clamp(raw_total, 30.0, 72.0)))

    return {
        "quant_baseline_pct": quant_baseline_pct,
        "score_breakdown": {
            "base": 50,
            "relative_strength_3m": rel_strength,
            "momentum_1m": momentum_1m,
            "fundamentals_quality": fundamentals_quality,
            "valuation_sanity": valuation_sanity,
            "raw_total": raw_total,
            "clamped_pct": quant_baseline_pct,
        },
    }
