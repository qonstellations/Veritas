"""Unit tests for deterministic QuantSnapshot calculations and temporal guards."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from veritas.data.quant import compute_quant_snapshot, filter_and_sort_candles
from veritas.schemas.market import CandleBar, Fundamentals


def _make_bar(bar_date: date, close: float, volume: float = 1_000.0) -> CandleBar:
    """Create a deterministic CandleBar fixture for a given date, close, and volume."""
    return CandleBar(
        date=bar_date,
        open=close,
        high=close,
        low=close,
        close=close,
        volume=volume,
    )


def _build_hand_calculated_stock_candles(as_of: date) -> list[CandleBar]:
    """Build 64 daily bars ending on ``as_of`` with exact hand-calculated metrics.

    - Index 0 ([-64]): close = 80.0
    - Indices 1..33: close = 100.0
    - Indices 34..63 (last 30 intervals): alternating +25% (125.0) and -20% (100.0)
      so index 42 ([-22]) has close = 125.0 and index 63 ([-1]) has close = 100.0.
    - Volumes: 1000.0 for indices 0..62, 1750.0 for index 63.
    """
    start = as_of - timedelta(days=63)
    bars: list[CandleBar] = []
    for idx in range(64):
        bar_date = start + timedelta(days=idx)
        if idx == 0:
            close = 80.0
        elif idx <= 33:
            close = 100.0
        elif (idx - 33) % 2 == 1:
            close = 125.0
        else:
            close = 100.0
        volume = 1_750.0 if idx == 63 else 1_000.0
        bars.append(_make_bar(bar_date=bar_date, close=close, volume=volume))
    return bars


def _build_hand_calculated_nifty_candles(as_of: date) -> list[CandleBar]:
    """Build 64 Nifty 50 daily bars ending on ``as_of`` yielding exactly +10.0% 3M return."""
    start = as_of - timedelta(days=63)
    bars: list[CandleBar] = []
    for idx in range(64):
        bar_date = start + timedelta(days=idx)
        close = 20_000.0 if idx == 0 else 22_000.0
        bars.append(_make_bar(bar_date=bar_date, close=close, volume=0.0))
    return bars


def test_filter_and_sort_candles_excludes_future_deduplicates_and_sorts() -> None:
    """Future bars are dropped, duplicate dates keep latest entry, and output is ascending."""
    as_of = date(2026, 12, 9)
    raw = [
        _make_bar(date(2026, 12, 9), close=105.0),
        _make_bar(date(2026, 12, 10), close=999.0),
        _make_bar(date(2026, 12, 7), close=101.0),
        _make_bar(date(2026, 12, 8), close=102.0),
        _make_bar(date(2026, 12, 7), close=103.5),
    ]
    snapshot_before = list(raw)

    filtered = filter_and_sort_candles(raw, as_of=as_of)

    assert raw == snapshot_before
    assert [bar.date for bar in filtered] == [
        date(2026, 12, 7),
        date(2026, 12, 8),
        date(2026, 12, 9),
    ]
    assert [bar.close for bar in filtered] == [103.5, 102.0, 105.0]


def test_compute_quant_snapshot_hand_calculated_metrics() -> None:
    """Verify exact deterministic values against hand-calculated synthetic fixtures."""
    as_of = date(2026, 12, 9)
    stock_candles = _build_hand_calculated_stock_candles(as_of)
    nifty_candles = _build_hand_calculated_nifty_candles(as_of)
    fundamentals = Fundamentals(
        pe_ratio=24.5,
        revenue_growth_yoy_pct=14.2,
        net_margin_pct=11.8,
        debt_to_equity=0.45,
        period_ended=as_of,
    )

    snapshot = compute_quant_snapshot(
        ticker="RELIANCE",
        instrument_key="NSE_EQ|INE002A01018",
        sector="Energy",
        as_of=as_of,
        source="upstox",
        stock_candles=stock_candles,
        nifty_candles=nifty_candles,
        fundamentals=fundamentals,
    )

    assert snapshot.ticker == "RELIANCE"
    assert snapshot.instrument_key == "NSE_EQ|INE002A01018"
    assert snapshot.sector == "Energy"
    assert snapshot.as_of == as_of
    assert snapshot.source == "upstox"
    assert snapshot.price_metrics.last_close == 100.0
    assert snapshot.price_metrics.return_1m_pct == -20.0
    assert snapshot.price_metrics.return_3m_pct == 25.0
    assert snapshot.price_metrics.vs_nifty50_3m_pct == 15.0
    # 15 returns of +0.25 and 15 of -0.20 => mean=0.025, stdev=0.225*sqrt(30/29)
    # annualized (%) = 22.5 * sqrt(30 * 252 / 29) = 363.282449... -> 363.28
    assert snapshot.price_metrics.annualized_volatility_30d == 363.28
    assert snapshot.price_metrics.volume_ratio_20d == 1.75
    assert snapshot.fundamentals == fundamentals


def test_compute_quant_snapshot_unsorted_and_reverse_chronological_invariance() -> None:
    """Reverse-chronological or arbitrarily ordered bars yield identical QuantSnapshot."""
    as_of = date(2026, 12, 9)
    stock_asc = _build_hand_calculated_stock_candles(as_of)
    nifty_asc = _build_hand_calculated_nifty_candles(as_of)

    expected = compute_quant_snapshot(
        ticker="TCS",
        instrument_key="NSE_EQ|INE467B01029",
        sector="IT Services",
        as_of=as_of,
        source="cache",
        stock_candles=stock_asc,
        nifty_candles=nifty_asc,
    )

    from_reversed = compute_quant_snapshot(
        ticker="TCS",
        instrument_key="NSE_EQ|INE467B01029",
        sector="IT Services",
        as_of=as_of,
        source="cache",
        stock_candles=list(reversed(stock_asc)),
        nifty_candles=list(reversed(nifty_asc)),
    )

    interleaved_stock = stock_asc[1::2] + stock_asc[0::2]
    interleaved_nifty = nifty_asc[1::2] + nifty_asc[0::2]
    from_interleaved = compute_quant_snapshot(
        ticker="TCS",
        instrument_key="NSE_EQ|INE467B01029",
        sector="IT Services",
        as_of=as_of,
        source="cache",
        stock_candles=interleaved_stock,
        nifty_candles=interleaved_nifty,
    )

    assert from_reversed == expected
    assert from_interleaved == expected


def test_compute_quant_snapshot_blocks_future_candles_and_future_fundamentals() -> None:
    """Candles after as_of and fundamentals with period_ended > as_of must not leak."""
    as_of = date(2026, 12, 9)
    stock_candles = _build_hand_calculated_stock_candles(as_of)
    nifty_candles = _build_hand_calculated_nifty_candles(as_of)

    baseline = compute_quant_snapshot(
        ticker="HDFCBANK",
        instrument_key="NSE_EQ|INE040A01034",
        sector="Financials",
        as_of=as_of,
        source="yfinance",
        stock_candles=stock_candles,
        nifty_candles=nifty_candles,
        fundamentals=None,
    )

    with_future = compute_quant_snapshot(
        ticker="HDFCBANK",
        instrument_key="NSE_EQ|INE040A01034",
        sector="Financials",
        as_of=as_of,
        source="yfinance",
        stock_candles=[
            *stock_candles,
            _make_bar(as_of + timedelta(days=1), close=5_000.0, volume=999_999.0),
            _make_bar(as_of + timedelta(days=2), close=10.0, volume=10.0),
        ],
        nifty_candles=[
            *nifty_candles,
            _make_bar(as_of + timedelta(days=1), close=99_999.0),
        ],
        fundamentals=Fundamentals(
            pe_ratio=18.0,
            revenue_growth_yoy_pct=22.0,
            net_margin_pct=19.5,
            debt_to_equity=1.1,
            period_ended=as_of + timedelta(days=1),
        ),
    )

    assert with_future == baseline
    assert with_future.fundamentals == Fundamentals()


def test_compute_quant_snapshot_retains_fundamentals_when_period_ended_is_none() -> None:
    """Fundamentals without period_ended are preserved when not explicitly post-as_of."""
    as_of = date(2026, 12, 9)
    stock_candles = [_make_bar(as_of, close=250.346)]
    fundamentals = Fundamentals(pe_ratio=19.4, net_margin_pct=12.0, period_ended=None)

    snapshot = compute_quant_snapshot(
        ticker="INFY",
        instrument_key="NSE_EQ|INE009A01021",
        sector="IT Services",
        as_of=as_of,
        source="upstox",
        stock_candles=stock_candles,
        fundamentals=fundamentals,
    )

    assert snapshot.price_metrics.last_close == 250.35
    assert snapshot.fundamentals == fundamentals


def test_compute_quant_snapshot_slices_tail_windows_when_history_exceeds_64_bars() -> None:
    """Extra leading bars before the 64-bar window do not affect trailing metrics."""
    as_of = date(2026, 12, 9)
    core_stock = _build_hand_calculated_stock_candles(as_of)
    core_nifty = _build_hand_calculated_nifty_candles(as_of)

    first_date = core_stock[0].date
    leading_stock = [
        _make_bar(first_date - timedelta(days=offset), close=999.0, volume=500_000.0)
        for offset in range(1, 12)
    ]
    leading_nifty = [
        _make_bar(first_date - timedelta(days=offset), close=12_345.0, volume=0.0)
        for offset in range(1, 12)
    ]

    expected = compute_quant_snapshot(
        ticker="RELIANCE",
        instrument_key="NSE_EQ|INE002A01018",
        sector="Energy",
        as_of=as_of,
        source="upstox",
        stock_candles=core_stock,
        nifty_candles=core_nifty,
        fundamentals=Fundamentals(pe_ratio=21.0, period_ended=as_of - timedelta(days=30)),
    )
    extended = compute_quant_snapshot(
        ticker="RELIANCE",
        instrument_key="NSE_EQ|INE002A01018",
        sector="Energy",
        as_of=as_of,
        source="upstox",
        stock_candles=[*leading_stock, *core_stock],
        nifty_candles=[*leading_nifty, *core_nifty],
        fundamentals=Fundamentals(pe_ratio=21.0, period_ended=as_of - timedelta(days=30)),
    )

    assert extended == expected


@pytest.mark.parametrize(
    ("num_bars", "expect_vol_ratio", "expect_1m", "expect_vol30", "expect_3m"),
    [
        (20, False, False, False, False),
        (21, True, False, False, False),
        (22, True, True, False, False),
        (31, True, True, True, False),
        (63, True, True, True, False),
        (64, True, True, True, True),
    ],
)
def test_compute_quant_snapshot_short_history_thresholds(
    num_bars: int,
    expect_vol_ratio: bool,
    expect_1m: bool,
    expect_vol30: bool,
    expect_3m: bool,
) -> None:
    """Each lookback metric stays None until its minimum bar count is met."""
    as_of = date(2026, 12, 9)
    start = as_of - timedelta(days=num_bars - 1)
    candles = [
        _make_bar(start + timedelta(days=idx), close=100.0 + idx, volume=500.0 + idx)
        for idx in range(num_bars)
    ]

    snapshot = compute_quant_snapshot(
        ticker="ICICIBANK",
        instrument_key="NSE_EQ|INE090A01021",
        sector="Financials",
        as_of=as_of,
        source="upstox",
        stock_candles=candles,
        nifty_candles=candles[:63],  # Insufficient for 3M benchmark return (<64 bars)
    )

    pm = snapshot.price_metrics
    assert pm.last_close == round(100.0 + (num_bars - 1), 2)
    assert (pm.volume_ratio_20d is not None) is expect_vol_ratio
    assert (pm.return_1m_pct is not None) is expect_1m
    assert (pm.annualized_volatility_30d is not None) is expect_vol30
    assert (pm.return_3m_pct is not None) is expect_3m
    assert pm.vs_nifty50_3m_pct is None


def test_compute_quant_snapshot_zero_volume_and_zero_close_guards() -> None:
    """Zero average prior volume and non-positive denominator closes return None safely."""
    as_of = date(2026, 12, 9)
    start = as_of - timedelta(days=63)

    zero_prior_volume = [
        _make_bar(
            start + timedelta(days=idx),
            close=0.0 if idx == 0 or idx == 42 else 100.0 + idx,
            volume=500.0 if idx == 63 else 0.0,
        )
        for idx in range(64)
    ]
    nifty_with_zero_base = [
        _make_bar(start + timedelta(days=idx), close=0.0 if idx == 0 else 20_000.0)
        for idx in range(64)
    ]

    snapshot = compute_quant_snapshot(
        ticker="SBIN",
        instrument_key="NSE_EQ|INE062A01020",
        sector="Financials",
        as_of=as_of,
        source="cache",
        stock_candles=zero_prior_volume,
        nifty_candles=nifty_with_zero_base,
    )

    pm = snapshot.price_metrics
    assert pm.last_close == 163.0
    assert pm.return_1m_pct is None
    assert pm.return_3m_pct is None
    assert pm.vs_nifty50_3m_pct is None
    assert pm.annualized_volatility_30d is None
    assert pm.volume_ratio_20d is None

    # Latest bar volume == 0 with positive prior 20-day mean yields 0.0 ratio
    positive_prior_zero_latest = [
        _make_bar(
            start + timedelta(days=idx),
            close=100.0 + idx,
            volume=0.0 if idx == 63 else 1_000.0,
        )
        for idx in range(64)
    ]
    snap_zero_latest = compute_quant_snapshot(
        ticker="SBIN",
        instrument_key="NSE_EQ|INE062A01020",
        sector="Financials",
        as_of=as_of,
        source="cache",
        stock_candles=positive_prior_zero_latest,
        nifty_candles=nifty_with_zero_base,
    )
    assert snap_zero_latest.price_metrics.volume_ratio_20d == 0.0
    assert snap_zero_latest.price_metrics.vs_nifty50_3m_pct is None


def test_compute_quant_snapshot_raises_when_empty_after_as_of() -> None:
    """Empty candle list or only future candles raises ValueError."""
    as_of = date(2026, 12, 9)

    with pytest.raises(ValueError, match="RELIANCE"):
        compute_quant_snapshot(
            ticker="RELIANCE",
            instrument_key="NSE_EQ|INE002A01018",
            sector="Energy",
            as_of=as_of,
            source="upstox",
            stock_candles=[],
        )

    future_only = [_make_bar(as_of + timedelta(days=1), close=1200.0)]
    with pytest.raises(ValueError, match="2026-12-09"):
        compute_quant_snapshot(
            ticker="RELIANCE",
            instrument_key="NSE_EQ|INE002A01018",
            sector="Energy",
            as_of=as_of,
            source="upstox",
            stock_candles=future_only,
        )
