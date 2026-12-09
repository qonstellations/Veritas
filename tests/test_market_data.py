"""Offline unit tests for watchlist, SQLite TTL cache, Upstox wrapper, and fallback chain."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from upstox_client.rest import ApiException

from veritas.config import Settings
from veritas.data.cache import TTLCache
from veritas.data.market_data import MarketDataService, MarketDataUnavailableError
from veritas.data.upstox_client import (
    ReadOnlyUpstoxClient,
    UpstoxAuthError,
    UpstoxRateLimitError,
)
from veritas.data.watchlist import (
    NIFTY50_BENCHMARK,
    build_instrument_for_symbol,
    get_watchlist_instrument,
    list_watchlist,
)
from veritas.schemas.market import CandleBar, Fundamentals


def _make_bar(dt: date, close: float, volume: float = 1_000_000.0) -> CandleBar:
    return CandleBar(
        date=dt,
        open=round(close * 0.995, 2),
        high=round(close * 1.01, 2),
        low=round(close * 0.99, 2),
        close=close,
        volume=volume,
    )


def _sample_candles(end_date: date, count: int = 30, start_px: float = 1000.0) -> list[CandleBar]:
    bars: list[CandleBar] = []
    cur = end_date - timedelta(days=count - 1)
    for i in range(count):
        bars.append(_make_bar(cur + timedelta(days=i), round(start_px + i * 2.5, 2), 1_200_000.0))
    return bars


def _api_exc(status: int, code: str, reason: str = "Error") -> ApiException:
    exc = ApiException(status=status, reason=reason)
    exc.body = f'{{"status":"error","errors":[{{"errorCode":"{code}","message":"{reason}"}}]}}'
    return exc


class FakeClock:
    def __init__(self, initial: float = 1_700_000_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# ---------------------------------------------------------------------------
# Watchlist Tests
# ---------------------------------------------------------------------------


def test_watchlist_verified_identifiers_and_case_insensitive_lookup() -> None:
    watchlist = list_watchlist()
    assert len(watchlist) == 10
    assert {item.ticker for item in watchlist} == {
        "HDFCBANK",
        "ICICIBANK",
        "TCS",
        "INFY",
        "RELIANCE",
        "LT",
        "BHARTIARTL",
        "ITC",
        "HINDUNILVR",
        "SUNPHARMA",
    }

    assert NIFTY50_BENCHMARK.instrument_key == "NSE_INDEX|Nifty 50"
    assert NIFTY50_BENCHMARK.yfinance_symbol == "^NSEI"

    rel = get_watchlist_instrument("reliance")
    assert rel is not None
    assert rel.instrument_key == "NSE_EQ|INE002A01018"
    assert rel.yfinance_symbol == "RELIANCE.NS"

    assert get_watchlist_instrument("HDFCBANK.ns") is not None
    assert get_watchlist_instrument("ine467b01029").ticker == "TCS"  # type: ignore[union-attr]
    assert get_watchlist_instrument("NSE_EQ|INE044A01036").ticker == "SUNPHARMA"  # type: ignore[union-attr]
    assert get_watchlist_instrument("UNKNOWN_TICKER") is None


def test_build_instrument_for_symbol_dynamic_lookup() -> None:
    wipro = build_instrument_for_symbol(
        "wipro",
        instrument_key="NSE_EQ|INE075A01022",
        company_name="Wipro Ltd.",
        sector="IT Services",
    )
    assert wipro.ticker == "WIPRO"
    assert wipro.instrument_key == "NSE_EQ|INE075A01022"
    assert wipro.isin == "INE075A01022"
    assert wipro.yfinance_symbol == "WIPRO.NS"
    assert wipro.sector == "IT Services"


# ---------------------------------------------------------------------------
# SQLite TTL Cache Tests
# ---------------------------------------------------------------------------


def test_sqlite_ttl_cache_hit_expiry_stale_and_parent_dir(tmp_path: Path) -> None:
    clock = FakeClock()
    db_path = tmp_path / "nested" / "cache_dir" / "veritas.sqlite"
    cache = TTLCache(db_path, clock_fn=clock)

    assert db_path.parent.exists()
    cache.set("key'\"--1", {"price": 1285.5}, ttl_seconds=60)
    assert cache.get("key'\"--1") == {"price": 1285.5}

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT updated_at, expires_at FROM ttl_cache WHERE cache_key = ?",
            ("key'\"--1",),
        ).fetchone()
    assert row is not None
    assert row[0] == pytest.approx(1_700_000_000.0)
    assert row[1] == pytest.approx(1_700_000_060.0)

    clock.advance(61)
    assert cache.get("key'\"--1", allow_stale=False) is None
    assert cache.get("key'\"--1", allow_stale=True) == {"price": 1285.5}


# ---------------------------------------------------------------------------
# Read-Only Upstox Client Tests
# ---------------------------------------------------------------------------


def test_no_forbidden_upstox_apis_in_data_module() -> None:
    forbidden = (
        "OrderApi",
        "OrderApiV3",
        "PortfolioApi",
        "PostTradeApi",
        "WebsocketApi",
        "ChargeApi",
        "update_kill_switch",
        "UsStocks",
    )
    data_dir = Path(__file__).resolve().parents[1] / "src" / "veritas" / "data"
    for py_file in data_dir.glob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in content, f"Forbidden Upstox reference {token!r} in {py_file.name}"


def test_upstox_client_reuses_single_api_client_and_never_leaks_secret() -> None:
    secret = "upstox-super-secret-token-999"
    with patch("veritas.data.upstox_client.upstox_client.ApiClient") as mock_api_client_cls:
        sentinel_client = object()
        mock_api_client_cls.return_value = sentinel_client
        client = ReadOnlyUpstoxClient(access_token=secret)

    assert mock_api_client_cls.call_count == 1
    assert client.is_available()
    assert secret not in repr(client)
    assert client._history_api.api_client is sentinel_client
    assert client._market_quote_api.api_client is sentinel_client
    assert client._instruments_api.api_client is sentinel_client
    assert client._fundamentals_api.api_client is sentinel_client
    assert client._market_timings_api.api_client is sentinel_client
    assert client._news_api.api_client is sentinel_client


def test_upstox_get_quotes_batch_single_call_and_chunking() -> None:
    calls: list[str] = []

    class FakeMarketQuoteApi:
        def get_ltp(self, instrument_key: str) -> SimpleNamespace:
            calls.append(instrument_key)
            keys = instrument_key.split(",")
            return SimpleNamespace(
                data={
                    f"NSE_EQ:{idx}": SimpleNamespace(
                        instrument_token=key,
                        last_price=100.0 + idx,
                        ltq=10,
                        volume=5000,
                        cp=99.0 + idx,
                    )
                    for idx, key in enumerate(keys)
                }
            )

    client = ReadOnlyUpstoxClient(market_quote_api=FakeMarketQuoteApi())
    quotes = client.get_quotes_batch(
        ["NSE_EQ|INE002A01018", "NSE_EQ|INE467B01029", "NSE_EQ|INE002A01018"]
    )
    assert len(calls) == 1
    assert calls[0] == "NSE_EQ|INE002A01018,NSE_EQ|INE467B01029"
    assert quotes["NSE_EQ|INE002A01018"]["last_price"] == 100.0
    assert quotes["NSE_EQ|INE467B01029"]["last_price"] == 101.0

    calls.clear()
    many_keys = [f"NSE_EQ|KEY{i}" for i in range(505)]
    batched = client.get_quotes_batch(many_keys)
    assert len(calls) == 2
    assert len(calls[0].split(",")) == 500
    assert len(calls[1].split(",")) == 5
    assert len(batched) == 505


def test_upstox_daily_candles_ascending_sort_and_as_of_filter() -> None:
    seen_args: list[tuple[str, str, str, str, str]] = []

    class FakeHistoryApi:
        def get_historical_candle_data1(
            self,
            instrument_key: str,
            unit: str,
            interval: str,
            to_date: str,
            from_date: str,
        ) -> SimpleNamespace:
            seen_args.append((instrument_key, unit, interval, to_date, from_date))
            # Unsorted + includes a future candle > to_date that must be excluded
            return SimpleNamespace(
                data=SimpleNamespace(
                    candles=[
                        ["2026-12-09T00:00:00+05:30", 1320.0, 1330.0, 1315.0, 1325.0, 9000, 0],
                        ["2026-12-08T00:00:00+05:30", 1300.0, 1312.0, 1295.0, 1310.0, 12000, 0],
                        ["2026-12-05T00:00:00+05:30", 1280.0, 1290.0, 1275.0, 1285.0, 10000, 0],
                        ["2026-12-07T00:00:00+05:30", 1290.0, 1302.0, 1288.0, 1298.0, 11000, 0],
                    ]
                )
            )

    client = ReadOnlyUpstoxClient(history_api=FakeHistoryApi())
    bars = client.get_daily_candles(
        "NSE_EQ|INE002A01018",
        from_date=date(2026, 12, 1),
        to_date=date(2026, 12, 8),
    )

    assert seen_args == [
        ("NSE_EQ|INE002A01018", "days", "1", "2026-12-08", "2026-12-01")
    ]
    assert [b.date for b in bars] == [
        date(2026, 12, 5),
        date(2026, 12, 7),
        date(2026, 12, 8),
    ]
    assert bars[-1].close == 1310.0


def test_upstox_fundamentals_excludes_future_periods_and_handles_partial_errors() -> None:
    class FakeFundamentalsApi:
        def get_key_ratios(self, isin: str) -> SimpleNamespace:
            return SimpleNamespace(
                data=[
                    SimpleNamespace(name="P/B", company_value="3.1", sector_value="2.4"),
                    SimpleNamespace(name="P/E", company_value="24.6", sector_value="20.1"),
                ]
            )

        def get_income_statement(
            self,
            isin: str,
            *,
            type: str,
            time_period: str,
        ) -> SimpleNamespace:
            assert type == "consolidated"
            assert time_period == "quarterly"
            return SimpleNamespace(
                data=SimpleNamespace(
                    income_statement=[
                        {
                            "category": "revenue",
                            "history": [
                                {"period": "Dec 2026", "value": 99999, "change": "+99.0%"},
                                {"period": "Sep 2026", "value": 11200, "change": "+8.0%"},
                                {"period": "Sep 2025", "value": 10000, "change": "+5.0%"},
                            ],
                        },
                        {
                            "category": "net_profit",
                            "history": [
                                {"period": "Dec 2026", "value": 88888},
                                {"period": "Sep 2026", "value": 2240},
                            ],
                        },
                    ]
                )
            )

        def get_balance_sheet(self, isin: str, *, type: str) -> SimpleNamespace:
            assert type == "consolidated"
            return SimpleNamespace(
                data=SimpleNamespace(
                    history=[
                        {"period": "Dec 2026", "total_debt": 999, "total_equity": 100},
                        {"period": "Sep 2026", "total_asset": 50000, "total_liability": 20000},
                    ],
                    full_statement=[
                        {
                            "particular": "Total Debt",
                            "history": [
                                {"period": "Dec 2026", "value": 9999},
                                {"period": "Sep 2026", "value": 4500},
                            ],
                        },
                        {
                            "particular": "Total Equity",
                            "history": [
                                {"period": "Dec 2026", "value": 1000},
                                {"period": "Sep 2026", "value": 15000},
                            ],
                        },
                    ],
                )
            )

    client = ReadOnlyUpstoxClient(fundamentals_api=FakeFundamentalsApi())
    fund = client.get_fundamentals("INE002A01018", as_of=date(2026, 12, 8))
    assert fund.pe_ratio == pytest.approx(24.6)
    assert fund.revenue_growth_yoy_pct == pytest.approx(12.0)
    assert fund.net_margin_pct == pytest.approx(20.0)
    assert fund.debt_to_equity == pytest.approx(0.30)
    assert fund.period_ended == date(2026, 9, 30)

    # All periods > as_of -> must exclude statement metrics & period_ended
    early_fund = client.get_fundamentals("INE002A01018", as_of=date(2025, 6, 30))
    assert early_fund.period_ended is None
    assert early_fund.revenue_growth_yoy_pct is None
    assert early_fund.net_margin_pct is None
    assert early_fund.debt_to_equity is None

    # Defensive partial failure on balance sheet (404)
    class PartialFundamentalsApi(FakeFundamentalsApi):
        def get_balance_sheet(self, isin: str, *, type: str) -> SimpleNamespace:
            raise _api_exc(404, "UDAPI100038", "Not Found")

    partial_client = ReadOnlyUpstoxClient(fundamentals_api=PartialFundamentalsApi())
    partial_fund = partial_client.get_fundamentals("INE002A01018", as_of=date(2026, 12, 8))
    assert partial_fund.pe_ratio == pytest.approx(24.6)
    assert partial_fund.revenue_growth_yoy_pct == pytest.approx(12.0)
    assert partial_fund.debt_to_equity is None


def test_upstox_429_exponential_backoff_and_401_cooldown() -> None:
    sleeps: list[float] = []
    attempts = 0

    class FlakyRateLimitHistoryApi:
        def get_historical_candle_data1(self, *args) -> SimpleNamespace:
            nonlocal attempts
            attempts += 1
            if attempts <= 2:
                raise _api_exc(429, "UDAPI10005", "Too Many Requests")
            return SimpleNamespace(
                data=SimpleNamespace(
                    candles=[["2026-12-08T00:00:00+05:30", 100.0, 102.0, 99.0, 101.0, 1000, 0]]
                )
            )

    client = ReadOnlyUpstoxClient(
        history_api=FlakyRateLimitHistoryApi(),
        max_retries=2,
        base_backoff_seconds=0.1,
        sleep_fn=sleeps.append,
    )
    bars = client.get_daily_candles("NSE_EQ|INE002A01018", date(2026, 12, 1), date(2026, 12, 8))
    assert len(bars) == 1
    assert sleeps == [pytest.approx(0.1), pytest.approx(0.2)]

    # Exhausted 429 raises UpstoxRateLimitError
    sleeps.clear()

    class Always429HistoryApi:
        def get_historical_candle_data1(self, *args) -> SimpleNamespace:
            raise _api_exc(429, "UDAPI10005", "Too Many Requests")

    exhausted = ReadOnlyUpstoxClient(
        history_api=Always429HistoryApi(),
        max_retries=2,
        base_backoff_seconds=0.05,
        sleep_fn=sleeps.append,
    )
    with pytest.raises(UpstoxRateLimitError):
        exhausted.get_daily_candles("NSE_EQ|INE002A01018", date(2026, 12, 1), date(2026, 12, 8))
    assert sleeps == [pytest.approx(0.05), pytest.approx(0.1)]

    # 401 triggers immediate cooldown with zero retries and skips subsequent calls
    clock = FakeClock()
    auth_calls = 0

    class UnauthorizedHistoryApi:
        def get_historical_candle_data1(self, *args) -> SimpleNamespace:
            nonlocal auth_calls
            auth_calls += 1
            raise _api_exc(401, "UDAPI100050", "Invalid token")

    auth_client = ReadOnlyUpstoxClient(
        history_api=UnauthorizedHistoryApi(),
        cooldown_seconds=1800,
        clock_fn=clock,
    )
    with pytest.raises(UpstoxAuthError):
        auth_client.get_daily_candles("NSE_EQ|INE002A01018", date(2026, 12, 1), date(2026, 12, 8))
    assert auth_calls == 1
    assert auth_client.in_auth_cooldown is True
    assert auth_client.is_available() is False

    with pytest.raises(UpstoxAuthError):
        auth_client.get_daily_candles("NSE_EQ|INE002A01018", date(2026, 12, 1), date(2026, 12, 8))
    assert auth_calls == 1


def test_upstox_market_status_and_instrument_search(tmp_path: Path) -> None:
    calls = 0

    class FakeTimingsApi:
        def get_market_status(self, exchange: str) -> SimpleNamespace:
            nonlocal calls
            calls += 1
            return SimpleNamespace(
                data=SimpleNamespace(
                    exchange=exchange,
                    status="NORMAL_OPEN",
                    last_updated=1700000000,
                )
            )

    class FakeInstrumentsApi:
        def search_instrument(self, query: str, **kwargs) -> SimpleNamespace:
            assert kwargs == {"exchanges": "NSE", "segments": "EQ", "records": 10}
            return SimpleNamespace(
                data=[
                    {
                        "trading_symbol": "WIPRO",
                        "name": "WIPRO LIMITED",
                        "instrument_key": "NSE_EQ|INE075A01022",
                        "isin": "INE075A01022",
                    }
                ]
            )

    cache = TTLCache(tmp_path / "status.sqlite")
    client = ReadOnlyUpstoxClient(
        market_timings_api=FakeTimingsApi(),
        instruments_api=FakeInstrumentsApi(),
        cache=cache,
    )

    st1 = client.get_market_status("NSE")
    st2 = client.get_market_status("NSE")
    assert st1["status"] == "NORMAL_OPEN"
    assert st2["status"] == "NORMAL_OPEN"
    assert calls == 1

    hits = client.search_instruments("Wipro")
    assert len(hits) == 1
    assert hits[0]["instrument_key"] == "NSE_EQ|INE075A01022"


# ---------------------------------------------------------------------------
# MarketDataService Fallback Chain & Snapshot Tests
# ---------------------------------------------------------------------------


def test_market_data_service_upstox_then_fresh_cache(tmp_path: Path) -> None:
    as_of = date(2026, 12, 8)
    clock = FakeClock()
    cache = TTLCache(tmp_path / "md.sqlite", clock_fn=clock)
    settings = Settings(
        _env_file=None,
        cache_db_path=tmp_path / "md.sqlite",
        upstox_access_token="fake-upstox-token",
    )

    candle_calls = 0

    class FakeHistoryApi:
        def get_historical_candle_data1(
            self,
            instrument_key: str,
            unit: str,
            interval: str,
            to_date: str,
            from_date: str,
        ) -> SimpleNamespace:
            nonlocal candle_calls
            candle_calls += 1
            base = 24000.0 if instrument_key == NIFTY50_BENCHMARK.instrument_key else 1280.0
            return SimpleNamespace(
                data=SimpleNamespace(
                    candles=[
                        [
                            "2026-12-08T00:00:00+05:30",
                            base + 5,
                            base + 12,
                            base - 4,
                            base + 10,
                            5000,
                            0,
                        ],
                        [
                            "2026-12-07T00:00:00+05:30",
                            base,
                            base + 8,
                            base - 5,
                            base + 3,
                            4500,
                            0,
                        ],
                    ]
                )
            )

    class FakeFundamentalsApi:
        def get_key_ratios(self, isin: str) -> SimpleNamespace:
            return SimpleNamespace(data=[{"name": "P/E", "company_value": "24.5"}])

        def get_income_statement(self, isin: str, **kwargs) -> SimpleNamespace:
            return SimpleNamespace(
                data={
                    "income_statement": [
                        {
                            "category": "revenue",
                            "history": [{"period": "Sep 2026", "value": 1000, "change": "+9.2%"}],
                        },
                        {
                            "category": "net_profit",
                            "history": [{"period": "Sep 2026", "value": 120}],
                        },
                    ]
                }
            )

        def get_balance_sheet(self, isin: str, **kwargs) -> SimpleNamespace:
            return SimpleNamespace(
                data={"history": [{"period": "Sep 2026", "debt_to_equity": 0.42}]}
            )

    upstox = ReadOnlyUpstoxClient(
        history_api=FakeHistoryApi(),
        fundamentals_api=FakeFundamentalsApi(),
        cache=cache,
    )

    def fail_yf(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("yfinance must not be called when Upstox succeeds")

    service = MarketDataService(
        settings=settings,
        cache=cache,
        upstox_client=upstox,
        yfinance_fetcher=fail_yf,
    )

    bundle1 = service.fetch_stock_bundle("RELIANCE", as_of=as_of)
    assert bundle1.source == "upstox"
    assert [b.date for b in bundle1.stock_candles] == [date(2026, 12, 7), date(2026, 12, 8)]
    assert bundle1.fundamentals.pe_ratio == pytest.approx(24.5)
    assert bundle1.fundamentals.net_margin_pct == pytest.approx(12.0)
    assert candle_calls == 2  # stock + nifty50

    # Second call hits fresh TTL cache with zero Upstox/yfinance calls
    bundle2 = service.fetch_stock_bundle("RELIANCE", as_of=as_of)
    assert bundle2.source == "cache"
    assert candle_calls == 2


def test_market_data_service_401_and_429_fallback_to_yfinance(tmp_path: Path) -> None:
    as_of = date(2026, 12, 8)
    cache = TTLCache(tmp_path / "fallback.sqlite")
    settings = Settings(_env_file=None, cache_db_path=tmp_path / "fallback.sqlite")

    upstox_calls = 0

    class UnauthorizedHistoryApi:
        def get_historical_candle_data1(self, *args) -> SimpleNamespace:
            nonlocal upstox_calls
            upstox_calls += 1
            raise _api_exc(401, "UDAPI100050", "Token expired")

    upstox_401 = ReadOnlyUpstoxClient(history_api=UnauthorizedHistoryApi(), cooldown_seconds=3600)

    yf_calls: list[str] = []

    def fake_yf(symbol: str, from_date: date, to_date: date):
        yf_calls.append(symbol)
        if symbol == "^NSEI":
            return _sample_candles(to_date, count=10, start_px=24100.0), Fundamentals()
        return (
            _sample_candles(to_date, count=10, start_px=4050.0),
            Fundamentals(pe_ratio=28.4, net_margin_pct=19.1, period_ended=date(2026, 9, 30)),
        )

    service = MarketDataService(
        settings=settings,
        cache=cache,
        upstox_client=upstox_401,
        yfinance_fetcher=fake_yf,
    )

    tcs_bundle = service.fetch_stock_bundle("TCS", as_of=as_of)
    assert tcs_bundle.source == "yfinance"
    assert upstox_calls == 1  # tripped cooldown on TCS, skipped for NIFTY50!
    assert upstox_401.in_auth_cooldown is True
    assert yf_calls == ["TCS.NS", "^NSEI"]
    assert tcs_bundle.fundamentals.pe_ratio == pytest.approx(28.4)

    # Subsequent ticker call must skip Upstox immediately while in 401 cooldown
    infy_bundle = service.fetch_stock_bundle("INFY", as_of=as_of)
    assert infy_bundle.source == "yfinance"
    assert upstox_calls == 1

    # Verify exhausted 429 also falls back to yfinance
    sleeps: list[float] = []

    class Always429Api:
        def get_historical_candle_data1(self, *args) -> SimpleNamespace:
            raise _api_exc(429, "UDAPI10005", "Rate limited")

    upstox_429 = ReadOnlyUpstoxClient(
        history_api=Always429Api(),
        max_retries=1,
        base_backoff_seconds=0.01,
        sleep_fn=sleeps.append,
    )
    service_429 = MarketDataService(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "f429.sqlite"),
        cache=TTLCache(tmp_path / "f429.sqlite"),
        upstox_client=upstox_429,
        yfinance_fetcher=fake_yf,
    )
    lt_bundle = service_429.fetch_stock_bundle("LT", as_of=as_of)
    assert lt_bundle.source == "yfinance"
    assert sleeps == [pytest.approx(0.01), pytest.approx(0.01)]


def test_market_data_service_falls_back_to_stale_cache_then_committed_snapshots(
    tmp_path: Path,
) -> None:
    as_of = date(2026, 12, 8)
    clock = FakeClock()
    cache = TTLCache(tmp_path / "stale.sqlite", clock_fn=clock)
    settings = Settings(_env_file=None, cache_db_path=tmp_path / "stale.sqlite")

    # Warm expired cache for ITC and NIFTY50
    itc = get_watchlist_instrument("ITC")
    assert itc is not None
    from_date = as_of - timedelta(days=160)
    cache.set(
        f"candles:{itc.instrument_key}:{from_date.isoformat()}:{as_of.isoformat()}",
        [b.model_dump(mode="json") for b in _sample_candles(as_of, count=5, start_px=475.0)],
        ttl_seconds=10,
    )
    cache.set(
        f"candles:{NIFTY50_BENCHMARK.instrument_key}:{from_date.isoformat()}:{as_of.isoformat()}",
        [b.model_dump(mode="json") for b in _sample_candles(as_of, count=5, start_px=24500.0)],
        ttl_seconds=10,
    )
    clock.advance(20)  # now expired -> fresh miss, stale hit

    def failing_yf(*args, **kwargs):
        raise RuntimeError("Yahoo offline")

    service = MarketDataService(
        settings=settings,
        cache=cache,
        upstox_client=ReadOnlyUpstoxClient(access_token=None),
        yfinance_fetcher=failing_yf,
    )

    stale_bundle = service.fetch_stock_bundle("ITC", as_of=as_of)
    assert stale_bundle.source == "cache"
    assert len(stale_bundle.stock_candles) == 5
    assert stale_bundle.stock_candles[-1].close == pytest.approx(485.0)

    # Empty cache + failing Upstox & yfinance -> falls back to committed market_snapshots.json
    empty_cache = TTLCache(tmp_path / "empty.sqlite")
    snapshot_service = MarketDataService(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "empty.sqlite"),
        cache=empty_cache,
        upstox_client=ReadOnlyUpstoxClient(access_token=None),
        yfinance_fetcher=failing_yf,
    )

    for inst in list_watchlist():
        bundle = snapshot_service.fetch_stock_bundle(inst.ticker, as_of=as_of)
        assert bundle.source == "cache"
        assert len(bundle.stock_candles) >= 90
        assert len(bundle.nifty_candles) >= 90
        assert bundle.stock_candles[-1].date == as_of
        assert bundle.stock_candles == sorted(bundle.stock_candles, key=lambda b: b.date)
        assert bundle.fundamentals.pe_ratio is not None
        assert bundle.fundamentals.period_ended is not None
        assert bundle.fundamentals.period_ended <= as_of

    # Historical as_of must exclude bars after as_of and exclude post-as_of fundamentals
    oct_15 = date(2026, 9, 15)
    hist_bundle = snapshot_service.fetch_stock_bundle("RELIANCE", as_of=oct_15)
    assert hist_bundle.source == "cache"
    assert all(bar.date <= oct_15 for bar in hist_bundle.stock_candles)
    assert hist_bundle.fundamentals.period_ended is None  # 2026-09-30 > 2026-09-15

    # Unknown ticker with no snapshot raises MarketDataUnavailableError
    with pytest.raises(MarketDataUnavailableError):
        snapshot_service.fetch_stock_bundle("NONEXISTENT_CO", as_of=as_of)


def test_search_nse_instruments_prioritizes_watchlist_and_merges_upstox(tmp_path: Path) -> None:
    class FakeInstrumentsApi:
        def search_instrument(self, query: str, **kwargs) -> SimpleNamespace:
            return SimpleNamespace(
                data=[
                    {
                        "trading_symbol": "INFY",
                        "name": "Infosys Limited",
                        "instrument_key": "NSE_EQ|INE009A01021",
                        "isin": "INE009A01021",
                    },
                    {
                        "trading_symbol": "WIPRO",
                        "name": "Wipro Limited",
                        "instrument_key": "NSE_EQ|INE075A01022",
                        "isin": "INE075A01022",
                    },
                ]
            )

    service = MarketDataService(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "search.sqlite"),
        cache=TTLCache(tmp_path / "search.sqlite"),
        upstox_client=ReadOnlyUpstoxClient(instruments_api=FakeInstrumentsApi()),
    )

    results = service.search_nse_instruments("IT")
    tickers = [inst.ticker for inst in results]
    assert "TCS" in tickers
    assert "INFY" in tickers
    assert tickers.count("INFY") == 1  # deduplicated
    assert "WIPRO" in tickers


def test_enable_live_network_false_skips_upstox_and_yfinance(tmp_path: Path) -> None:
    as_of = date(2026, 12, 8)

    def fail_if_called(*args, **kwargs):  # pragma: no cover - must not be called
        raise AssertionError("Live fetchers must not be called when enable_live_network=False")

    class FailUpstoxHistory:
        def get_historical_candle_data1(self, *args):  # pragma: no cover
            raise AssertionError("Upstox must not be called when enable_live_network=False")

    service = MarketDataService(
        settings=Settings(
            _env_file=None,
            cache_db_path=tmp_path / "offline.sqlite",
            enable_live_network=False,
        ),
        cache=TTLCache(tmp_path / "offline.sqlite"),
        upstox_client=ReadOnlyUpstoxClient(history_api=FailUpstoxHistory()),
        yfinance_fetcher=fail_if_called,
    )
    bundle = service.fetch_stock_bundle("HDFCBANK", as_of=as_of)
    assert bundle.source == "cache"
    assert bundle.instrument.ticker == "HDFCBANK"
    assert len(bundle.stock_candles) >= 90
    assert bundle.fundamentals.pe_ratio is not None


def test_upstox_get_instrument_news_uses_instrument_keys_category() -> None:
    seen: list[dict[str, object]] = []

    class FakeNewsApi:
        def get_news(self, category: str, **kwargs) -> SimpleNamespace:
            seen.append({"category": category, **kwargs})
            return SimpleNamespace(
                data=[SimpleNamespace(heading="TCS Q2 update", summary="Steady margins.")]
            )

    client = ReadOnlyUpstoxClient(news_api=FakeNewsApi())
    items = client.get_instrument_news(["NSE_EQ|INE467B01029"])
    assert len(items) == 1
    assert items[0]["heading"] == "TCS Q2 update"
    assert seen == [
        {
            "category": "instrument_keys",
            "instrument_keys": "NSE_EQ|INE467B01029",
            "page_number": 1,
            "page_size": 20,
        }
    ]


def test_upstox_news_empty_dict_and_corporate_actions() -> None:
    class EmptyDictNewsApi:
        def get_news(self, category: str, **kwargs) -> dict[str, object]:
            return {"data": {}, "status": "success"}

    class FakeCorpFundamentalsApi:
        def get_corporate_actions(self, isin: str) -> SimpleNamespace:
            return SimpleNamespace(
                data=[{"name": "Dividend", "amount": 6.0, "ex_date": "2026-06-05"}]
            )

    client = ReadOnlyUpstoxClient(
        news_api=EmptyDictNewsApi(),
        fundamentals_api=FakeCorpFundamentalsApi(),
    )
    assert client.get_instrument_news(["NSE_EQ|INE002A01018"]) == []
    actions = client.get_corporate_actions("INE002A01018")
    assert len(actions) == 1
    assert actions[0]["amount"] == 6.0


def test_batched_watchlist_quotes_uses_single_call_and_closed_market_ttl(tmp_path: Path) -> None:
    calls: list[str] = []

    class FakeMarketQuoteApi:
        def get_ltp(self, instrument_key: str) -> SimpleNamespace:
            calls.append(instrument_key)
            return SimpleNamespace(
                data={
                    "NSE_EQ:RELIANCE": SimpleNamespace(
                        instrument_token="NSE_EQ|INE002A01018",
                        last_price=1310.0,
                        volume=100000,
                        cp=1300.0,
                    )
                }
            )

    class FakeTimingsApi:
        def get_market_status(self, exchange: str) -> SimpleNamespace:
            return SimpleNamespace(data=SimpleNamespace(exchange=exchange, status="CLOSED"))

    service = MarketDataService(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "quotes.sqlite"),
        cache=TTLCache(tmp_path / "quotes.sqlite"),
        upstox_client=ReadOnlyUpstoxClient(
            market_quote_api=FakeMarketQuoteApi(),
            market_timings_api=FakeTimingsApi(),
        ),
    )

    first = service.fetch_watchlist_quotes()
    second = service.fetch_watchlist_quotes()
    assert len(calls) == 1  # single batched call, then cached
    assert "NSE_EQ|INE002A01018" in calls[0]
    assert "NSE_INDEX|Nifty 50" in calls[0]
    assert first == second
    assert first["NSE_EQ|INE002A01018"]["last_price"] == 1310.0


def test_empty_upstox_fundamentals_falls_back_to_snapshot(tmp_path: Path) -> None:
    class UpstoxCandlesOnly:
        def get_historical_candle_data1(self, *args) -> SimpleNamespace:
            return SimpleNamespace(
                data=SimpleNamespace(
                    candles=[
                        ["2026-12-08T00:00:00+05:30", 1290.0, 1300.0, 1280.0, 1295.0, 100000, 0]
                    ]
                )
            )

    class EmptyFundamentalsApi:
        def get_key_ratios(self, isin: str) -> SimpleNamespace:
            return SimpleNamespace(data=[])

        def get_income_statement(self, isin: str, **kwargs) -> SimpleNamespace:
            return SimpleNamespace(data={"income_statement": []})

        def get_balance_sheet(self, isin: str, **kwargs) -> SimpleNamespace:
            return SimpleNamespace(data={"history": []})

    def failing_yf(*args, **kwargs):
        raise RuntimeError("yf offline")

    service = MarketDataService(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "empty_fund.sqlite"),
        cache=TTLCache(tmp_path / "empty_fund.sqlite"),
        upstox_client=ReadOnlyUpstoxClient(
            history_api=UpstoxCandlesOnly(),
            fundamentals_api=EmptyFundamentalsApi(),
        ),
        yfinance_fetcher=failing_yf,
    )
    bundle = service.fetch_stock_bundle("RELIANCE", as_of=date(2026, 12, 8))
    assert bundle.fundamentals.pe_ratio is not None
