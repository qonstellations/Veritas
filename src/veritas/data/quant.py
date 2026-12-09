"""Deterministic quantitative snapshot and candle normalization calculations."""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import date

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


def compute_quant_snapshot(
    ticker: str,
    instrument_key: str,
    sector: str,
    as_of: date,
    source: MarketDataSource,
    stock_candles: Sequence[CandleBar],
    nifty_candles: Sequence[CandleBar] | None = None,
    fundamentals: Fundamentals | None = None,
) -> QuantSnapshot:
    """Compute a deterministic point-in-time QuantSnapshot from OHLCV and fundamentals."""
    filtered_stock = filter_and_sort_candles(stock_candles, as_of)
    if not filtered_stock:
        raise ValueError(
            f"No stock candles available for {ticker} on or before {as_of.isoformat()}."
        )

    return_1m_pct = _compute_trailing_return_pct(filtered_stock, _TRADING_DAYS_1M)
    return_3m_pct = _compute_trailing_return_pct(filtered_stock, _TRADING_DAYS_3M)

    vs_nifty50_3m_pct: float | None = None
    if return_3m_pct is not None and nifty_candles is not None:
        filtered_nifty = filter_and_sort_candles(nifty_candles, as_of)
        nifty_3m_pct = _compute_trailing_return_pct(filtered_nifty, _TRADING_DAYS_3M)
        if nifty_3m_pct is not None:
            vs_nifty50_3m_pct = round(return_3m_pct - nifty_3m_pct, 2)

    price_metrics = PriceMetrics(
        last_close=round(filtered_stock[-1].close, 2),
        return_1m_pct=return_1m_pct,
        return_3m_pct=return_3m_pct,
        vs_nifty50_3m_pct=vs_nifty50_3m_pct,
        annualized_volatility_30d=_compute_annualized_volatility_30d(filtered_stock),
        volume_ratio_20d=_compute_volume_ratio_20d(filtered_stock),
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
