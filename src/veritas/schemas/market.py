"""Market data, watchlist, and deterministic QuantSnapshot schemas."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

MarketDataSource = Literal["upstox", "yfinance", "cache"]


class CandleBar(BaseModel):
    """Single OHLCV daily bar normalized to ascending chronological order."""

    date: date
    open: float
    high: float
    low: float
    low_adjusted: float | None = Field(default=None, exclude=True)
    close: float
    volume: float = Field(ge=0.0)


class WatchlistInstrument(BaseModel):
    """Curated NSE equity metadata and Upstox/yfinance identifiers."""

    ticker: str
    company_name: str
    instrument_key: str
    isin: str
    sector: str
    yfinance_symbol: str


class PriceMetrics(BaseModel):
    """Deterministic price, relative return, volatility, and volume metrics."""

    last_close: float
    return_1m_pct: float | None = None
    return_3m_pct: float | None = None
    vs_nifty50_3m_pct: float | None = None
    annualized_volatility_30d: float | None = None
    volume_ratio_20d: float | None = None
    window_start: date | None = Field(default=None, exclude=True)
    window_return_pct: float | None = Field(default=None, exclude=True)
    vs_nifty50_window_pct: float | None = Field(default=None, exclude=True)


class Fundamentals(BaseModel):
    """Nullable point-in-time company fundamentals bounded by period_ended <= as_of."""

    pe_ratio: float | None = None
    revenue_growth_yoy_pct: float | None = None
    net_margin_pct: float | None = None
    debt_to_equity: float | None = None
    period_ended: date | None = None


class QuantSnapshot(BaseModel):
    """Canonical deterministic quantitative snapshot (never LLM-generated)."""

    ticker: str
    instrument_key: str
    sector: str
    as_of: date
    source: MarketDataSource
    price_metrics: PriceMetrics
    fundamentals: Fundamentals = Field(default_factory=Fundamentals)


class StockOverview(BaseModel):
    """Fast single-call company overview for instant header card rendering."""

    ticker: str
    company_name: str
    instrument_key: str
    sector: str
    last_price: float | None = None
    previous_close: float | None = None
    day_change: float | None = None
    day_change_pct: float | None = None
    market_cap_inr_cr: float | None = None
    market_cap_formatted: str | None = None
    pe_ratio: float | None = None
    company_description: str | None = None
    logo_url: str | None = None
    source: MarketDataSource = "cache"
    as_of: date
