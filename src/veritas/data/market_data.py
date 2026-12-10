"""Resilient NSE market-data service with Upstox primary, TTL cache, yfinance, and snapshots."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from veritas.config import Settings, get_settings
from veritas.data.cache import TTLCache
from veritas.data.upstox_client import ReadOnlyUpstoxClient, UpstoxError
from veritas.data.watchlist import (
    NIFTY50_BENCHMARK,
    build_instrument_for_symbol,
    get_company_description,
    get_company_logo_url,
    get_watchlist_instrument,
    instrument_from_search_result,
    is_benchmark_identifier,
    list_watchlist,
)
from veritas.schemas.market import (
    CandleBar,
    Fundamentals,
    MarketDataSource,
    StockOverview,
    WatchlistInstrument,
)

logger = logging.getLogger(__name__)

_DEFAULT_SNAPSHOT_PATH = (
    Path(__file__).resolve().parents[3] / "data" / "snapshots" / "market_snapshots.json"
)


class MarketDataUnavailableError(RuntimeError):
    """Raised when market candles cannot be resolved from any configured data tier."""


class MarketDataBundle(BaseModel):
    """Point-in-time market data package consumed by deterministic QuantSnapshot math."""

    instrument: WatchlistInstrument
    stock_candles: list[CandleBar]
    nifty_candles: list[CandleBar]
    fundamentals: Fundamentals = Field(default_factory=Fundamentals)
    source: MarketDataSource
    as_of: date | None = None


YFinanceFetcher = Callable[
    [str, date, date],
    tuple[list[CandleBar], Fundamentals] | list[CandleBar],
]


def _normalize_candles(
    raw_candles: Sequence[CandleBar | dict[str, Any]],
    as_of: date,
) -> list[CandleBar]:
    """Validate bars, enforce bar.date <= as_of, deduplicate dates, and sort ascending."""
    by_date: dict[date, CandleBar] = {}
    for item in raw_candles:
        bar = item if isinstance(item, CandleBar) else CandleBar.model_validate(item)
        if bar.date <= as_of:
            by_date[bar.date] = bar
    return [by_date[dt] for dt in sorted(by_date)]


def _sanitize_fundamentals(fundamentals: Fundamentals, as_of: date) -> Fundamentals:
    """Drop fundamental metrics if their reporting period post-dates as_of."""
    if fundamentals.period_ended is not None and fundamentals.period_ended > as_of:
        return Fundamentals()
    return fundamentals


def _has_fundamental_values(fundamentals: Fundamentals) -> bool:
    """Return True when at least one quantitative fundamental metric is populated."""
    return any(
        val is not None
        for val in (
            fundamentals.pe_ratio,
            fundamentals.revenue_growth_yoy_pct,
            fundamentals.net_margin_pct,
            fundamentals.debt_to_equity,
        )
    )


def _parse_yfinance_result(
    raw: tuple[list[CandleBar], Fundamentals] | list[CandleBar],
    as_of: date,
) -> tuple[list[CandleBar], Fundamentals | None]:
    if isinstance(raw, tuple):
        candles_raw, fundamentals = raw
        return _normalize_candles(candles_raw, as_of), _sanitize_fundamentals(fundamentals, as_of)
    return _normalize_candles(raw, as_of), None


def _df_col_date(col: Any) -> date | None:
    if isinstance(col, datetime):
        return col.date()
    if isinstance(col, date):
        return col
    if hasattr(col, "to_pydatetime"):
        return col.to_pydatetime().date()
    try:
        return date.fromisoformat(str(col)[:10])
    except ValueError:
        return None


def _finite_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _lookup_statement_row(df: Any, candidates: Sequence[str], col: Any) -> float | None:
    if df is None or getattr(df, "empty", True) or col not in df.columns:
        return None
    index_map = {str(idx).strip().lower(): idx for idx in df.index}
    for name in candidates:
        matched_idx = index_map.get(name.lower())
        if matched_idx is not None:
            return _finite_float(df.loc[matched_idx, col])
    return None


def _extract_yfinance_fundamentals(ticker_obj: Any, as_of: date) -> Fundamentals:
    """Extract conservative as_of-bounded fundamentals from yfinance Ticker."""
    pe_ratio: float | None = None
    try:
        info = ticker_obj.info or {}
        pe_ratio = _finite_float(info.get("trailingPE"))
    except Exception:
        pe_ratio = None

    rev_growth: float | None = None
    net_margin: float | None = None
    income_period: date | None = None
    try:
        q_inc = ticker_obj.quarterly_income_stmt
        if q_inc is not None and not getattr(q_inc, "empty", True):
            valid_cols = [
                (dt, col)
                for col in q_inc.columns
                if (dt := _df_col_date(col)) is not None and dt <= as_of
            ]
            valid_cols.sort(key=lambda pair: pair[0], reverse=True)
            if valid_cols:
                latest_dt, latest_col = valid_cols[0]
                income_period = latest_dt
                rev_keys = ("Total Revenue", "Operating Revenue", "Revenue")
                ni_keys = ("Net Income", "Net Income Common Stockholders")
                rev_now = _lookup_statement_row(q_inc, rev_keys, latest_col)
                ni_now = _lookup_statement_row(q_inc, ni_keys, latest_col)
                if rev_now is not None and rev_now > 0 and ni_now is not None:
                    net_margin = round((ni_now / rev_now) * 100.0, 2)
                for dt, col in valid_cols[1:]:
                    if 330 <= (latest_dt - dt).days <= 400:
                        rev_prev = _lookup_statement_row(q_inc, rev_keys, col)
                        if rev_now is not None and rev_prev is not None and rev_prev > 0:
                            rev_growth = round(((rev_now - rev_prev) / rev_prev) * 100.0, 2)
                        break
    except Exception:
        pass

    debt_to_equity: float | None = None
    bs_period: date | None = None
    try:
        q_bs = ticker_obj.quarterly_balance_sheet
        if q_bs is not None and not getattr(q_bs, "empty", True):
            valid_cols = [
                (dt, col)
                for col in q_bs.columns
                if (dt := _df_col_date(col)) is not None and dt <= as_of
            ]
            valid_cols.sort(key=lambda pair: pair[0], reverse=True)
            if valid_cols:
                latest_dt, latest_col = valid_cols[0]
                bs_period = latest_dt
                debt = _lookup_statement_row(q_bs, ("Total Debt",), latest_col)
                if debt is None:
                    lt_debt = _lookup_statement_row(q_bs, ("Long Term Debt",), latest_col) or 0.0
                    st_debt = _lookup_statement_row(q_bs, ("Current Debt",), latest_col) or 0.0
                    if lt_debt or st_debt:
                        debt = lt_debt + st_debt
                equity = _lookup_statement_row(
                    q_bs,
                    ("Stockholders Equity", "Total Equity Gross Minority Interest"),
                    latest_col,
                )
                if debt is not None and equity is not None and equity > 0:
                    debt_to_equity = round(debt / equity, 2)
    except Exception:
        pass

    periods = [p for p in (income_period, bs_period) if p is not None]
    return Fundamentals(
        pe_ratio=pe_ratio,
        revenue_growth_yoy_pct=rev_growth,
        net_margin_pct=net_margin,
        debt_to_equity=debt_to_equity,
        period_ended=max(periods) if periods else None,
    )


def default_yfinance_fetcher(
    symbol: str,
    from_date: date,
    to_date: date,
) -> tuple[list[CandleBar], Fundamentals]:
    """Fetch daily OHLCV candles and bounded fundamentals from yfinance."""
    import yfinance as yf

    ticker_obj = yf.Ticker(symbol)
    history_df = ticker_obj.history(
        start=from_date.isoformat(),
        end=(to_date + timedelta(days=1)).isoformat(),
        interval="1d",
        auto_adjust=True,
    )
    candles: list[CandleBar] = []
    if history_df is not None and not getattr(history_df, "empty", True):
        for idx, row in history_df.iterrows():
            bar_date = _df_col_date(idx)
            if bar_date is None or bar_date > to_date:
                continue
            o = _finite_float(row.get("Open"))
            h = _finite_float(row.get("High"))
            low_val = _finite_float(row.get("Low"))
            c = _finite_float(row.get("Close"))
            vol = _finite_float(row.get("Volume"))
            if o is None or h is None or low_val is None or c is None:
                continue
            candles.append(
                CandleBar(
                    date=bar_date,
                    open=o,
                    high=h,
                    low=low_val,
                    close=c,
                    volume=max(0.0, vol if vol is not None else 0.0),
                )
            )

    fundamentals = (
        Fundamentals()
        if symbol.startswith("^")
        else _extract_yfinance_fundamentals(ticker_obj, to_date)
    )
    return _normalize_candles(candles, to_date), fundamentals


class MarketDataService:
    """Orchestrates cache, Upstox, yfinance, and local snapshot fallback chains."""

    def __init__(
        self,
        settings: Settings | None = None,
        cache: TTLCache | None = None,
        upstox_client: ReadOnlyUpstoxClient | None = None,
        yfinance_fetcher: YFinanceFetcher | None = None,
        snapshot_path: Path | str | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.cache = cache or TTLCache(self.settings.cache_db_path)
        if upstox_client is not None:
            self.upstox_client = upstox_client
        else:
            token = (
                self.settings.upstox_access_token.get_secret_value()
                if self.settings.has_upstox_token() and self.settings.upstox_access_token
                else None
            )
            self.upstox_client = ReadOnlyUpstoxClient(access_token=token, cache=self.cache)
        self.yfinance_fetcher: YFinanceFetcher = yfinance_fetcher or default_yfinance_fetcher
        self.snapshot_path = Path(snapshot_path) if snapshot_path else _DEFAULT_SNAPSHOT_PATH
        self._snapshot_cache: dict[str, Any] | None = None

    def _load_snapshots(self) -> dict[str, Any]:
        if self._snapshot_cache is not None:
            return self._snapshot_cache
        if not self.snapshot_path.exists():
            self._snapshot_cache = {}
            return self._snapshot_cache
        try:
            payload = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        self._snapshot_cache = payload if isinstance(payload, dict) else {}
        return self._snapshot_cache

    def _snapshot_entry(self, instrument: WatchlistInstrument) -> dict[str, Any] | None:
        snapshots = self._load_snapshots()
        instruments = snapshots.get("instruments")
        if not isinstance(instruments, dict):
            return None
        if instrument.instrument_key in instruments:
            return instruments[instrument.instrument_key]
        target_ticker = instrument.ticker.upper()
        for entry in instruments.values():
            if isinstance(entry, dict):
                inst_meta = entry.get("instrument")
                if (
                    isinstance(inst_meta, dict)
                    and str(inst_meta.get("ticker", "")).upper() == target_ticker
                ):
                    return entry
        return None

    def _snapshot_candles(self, instrument: WatchlistInstrument, as_of: date) -> list[CandleBar]:
        entry = self._snapshot_entry(instrument)
        if not entry:
            return []
        raw_candles = entry.get("candles")
        if not isinstance(raw_candles, list):
            return []
        return _normalize_candles(raw_candles, as_of)

    def _snapshot_fundamentals(self, instrument: WatchlistInstrument, as_of: date) -> Fundamentals:
        entry = self._snapshot_entry(instrument)
        if not entry:
            return Fundamentals()
        raw_fund = entry.get("fundamentals")
        if not isinstance(raw_fund, dict):
            return Fundamentals()
        return _sanitize_fundamentals(Fundamentals.model_validate(raw_fund), as_of)

    def _resolve_instrument(
        self,
        ticker_or_instrument: str | WatchlistInstrument,
    ) -> WatchlistInstrument:
        if isinstance(ticker_or_instrument, WatchlistInstrument):
            return ticker_or_instrument
        identifier = ticker_or_instrument.strip()
        if not identifier:
            raise ValueError("ticker_or_instrument must not be empty")
        if is_benchmark_identifier(identifier):
            return NIFTY50_BENCHMARK
        watchlist_match = get_watchlist_instrument(identifier)
        if watchlist_match is not None:
            return watchlist_match
        if self.settings.enable_live_network and self.upstox_client.is_available():
            try:
                hits = self.upstox_client.search_instruments(
                    identifier,
                    exchanges="NSE",
                    segments="EQ",
                    records=5,
                )
                for raw in hits:
                    parsed = instrument_from_search_result(raw)
                    if parsed is not None:
                        return parsed
            except UpstoxError as exc:
                logger.warning("Upstox search fallback for %s: %s", identifier, exc)
        return build_instrument_for_symbol(identifier)

    def _cache_candles_key(self, instrument_key: str, from_date: date, as_of: date) -> str:
        return f"candles:{instrument_key}:{from_date.isoformat()}:{as_of.isoformat()}"

    def _cache_fundamentals_key(self, isin: str, as_of: date) -> str:
        return f"fundamentals:{isin}:{as_of.isoformat()}"

    def _load_cached_candles(
        self,
        cache_key: str,
        as_of: date,
        *,
        allow_stale: bool,
    ) -> list[CandleBar] | None:
        cached = self.cache.get(cache_key, allow_stale=allow_stale)
        if not isinstance(cached, list) or not cached:
            return None
        bars = _normalize_candles(cached, as_of)
        return bars or None

    def _store_cached_candles(self, cache_key: str, candles: list[CandleBar]) -> None:
        self.cache.set(
            cache_key,
            [bar.model_dump(mode="json") for bar in candles],
            ttl_seconds=self.settings.candles_ttl_seconds,
        )

    def _fetch_candle_series(
        self,
        instrument: WatchlistInstrument,
        from_date: date,
        as_of: date,
    ) -> tuple[list[CandleBar], MarketDataSource, Fundamentals | None]:
        cache_key = self._cache_candles_key(instrument.instrument_key, from_date, as_of)

        # 1. Fresh TTL cache
        fresh = self._load_cached_candles(cache_key, as_of, allow_stale=False)
        if fresh:
            return fresh, "cache", None

        # 2. Upstox primary
        if self.settings.enable_live_network and self.upstox_client.is_available():
            try:
                bars = self.upstox_client.get_daily_candles(
                    instrument.instrument_key,
                    from_date,
                    as_of,
                )
                bars = _normalize_candles(bars, as_of)
                if bars:
                    self._store_cached_candles(cache_key, bars)
                    return bars, "upstox", None
            except UpstoxError as exc:
                logger.warning("Upstox candle fetch failed for %s: %s", instrument.ticker, exc)

        # 3. yfinance fallback
        if self.settings.enable_live_network:
            try:
                yf_raw = self.yfinance_fetcher(instrument.yfinance_symbol, from_date, as_of)
                bars, yf_fundamentals = _parse_yfinance_result(yf_raw, as_of)
                if bars:
                    self._store_cached_candles(cache_key, bars)
                    return bars, "yfinance", yf_fundamentals
            except Exception as exc:
                logger.warning("yfinance candle fetch failed for %s: %s", instrument.ticker, exc)

        # 4. Stale TTL cache
        stale = self._load_cached_candles(cache_key, as_of, allow_stale=True)
        if stale:
            return stale, "cache", None

        # 5. Pre-warmed local snapshots
        snapshot_bars = self._snapshot_candles(instrument, as_of)
        if snapshot_bars:
            return snapshot_bars, "cache", None

        raise MarketDataUnavailableError(
            f"No market candles available for {instrument.ticker} as of {as_of.isoformat()}"
        )

    def _fetch_fundamentals(
        self,
        instrument: WatchlistInstrument,
        as_of: date,
        *,
        from_date: date,
        prefetched_yf: Fundamentals | None,
        candle_source: MarketDataSource,
    ) -> Fundamentals:
        if instrument.instrument_key == NIFTY50_BENCHMARK.instrument_key:
            return Fundamentals()

        cache_key = self._cache_fundamentals_key(instrument.isin, as_of)

        # 1. Fresh TTL cache
        cached = self.cache.get(cache_key, allow_stale=False)
        if isinstance(cached, dict):
            return _sanitize_fundamentals(Fundamentals.model_validate(cached), as_of)

        # 2. Already fetched from yfinance alongside candles
        if (
            candle_source == "yfinance"
            and prefetched_yf is not None
            and _has_fundamental_values(prefetched_yf)
        ):
            sanitized = _sanitize_fundamentals(prefetched_yf, as_of)
            if _has_fundamental_values(sanitized):
                self.cache.set(
                    cache_key,
                    sanitized.model_dump(mode="json"),
                    ttl_seconds=self.settings.fundamentals_ttl_seconds,
                )
                return sanitized

        # 3. Upstox primary (when live network & Upstox available)
        if self.settings.enable_live_network and self.upstox_client.is_available():
            try:
                fund = _sanitize_fundamentals(
                    self.upstox_client.get_fundamentals(instrument.isin, as_of),
                    as_of,
                )
                if _has_fundamental_values(fund):
                    self.cache.set(
                        cache_key,
                        fund.model_dump(mode="json"),
                        ttl_seconds=self.settings.fundamentals_ttl_seconds,
                    )
                    return fund
            except UpstoxError as exc:
                logger.warning(
                    "Upstox fundamentals fetch failed for %s: %s",
                    instrument.ticker,
                    exc,
                )

        # 4. yfinance fallback (if not already tried)
        if self.settings.enable_live_network and candle_source != "yfinance":
            try:
                _, yf_fund = _parse_yfinance_result(
                    self.yfinance_fetcher(instrument.yfinance_symbol, from_date, as_of),
                    as_of,
                )
                if yf_fund is not None and _has_fundamental_values(yf_fund):
                    self.cache.set(
                        cache_key,
                        yf_fund.model_dump(mode="json"),
                        ttl_seconds=self.settings.fundamentals_ttl_seconds,
                    )
                    return yf_fund
            except Exception as exc:
                logger.warning(
                    "yfinance fundamentals fetch failed for %s: %s",
                    instrument.ticker,
                    exc,
                )

        # 5. Stale TTL cache
        stale = self.cache.get(cache_key, allow_stale=True)
        if isinstance(stale, dict):
            return _sanitize_fundamentals(Fundamentals.model_validate(stale), as_of)

        # 6. Pre-warmed snapshot
        return self._snapshot_fundamentals(instrument, as_of)

    def fetch_stock_bundle(
        self,
        ticker_or_instrument: str | WatchlistInstrument,
        as_of: date,
        lookback_days: int = 160,
    ) -> MarketDataBundle:
        """Fetch stock candles, Nifty 50 benchmark candles, and fundamentals <= as_of."""
        instrument = self._resolve_instrument(ticker_or_instrument)
        from_date = as_of - timedelta(days=lookback_days)

        stock_candles, stock_source, prefetched_yf = self._fetch_candle_series(
            instrument,
            from_date,
            as_of,
        )
        if instrument.instrument_key == NIFTY50_BENCHMARK.instrument_key:
            nifty_candles = list(stock_candles)
            fundamentals = Fundamentals()
        else:
            nifty_candles, _, _ = self._fetch_candle_series(
                NIFTY50_BENCHMARK,
                from_date,
                as_of,
            )
            fundamentals = self._fetch_fundamentals(
                instrument,
                as_of,
                from_date=from_date,
                prefetched_yf=prefetched_yf,
                candle_source=stock_source,
            )

        return MarketDataBundle(
            instrument=instrument,
            stock_candles=stock_candles,
            nifty_candles=nifty_candles,
            fundamentals=fundamentals,
            source=stock_source,
            as_of=as_of,
        )

    def search_nse_instruments(self, query: str) -> list[WatchlistInstrument]:
        """Search curated watchlist first, then Upstox InstrumentsApi when available."""
        clean = query.strip()
        if not clean:
            return list_watchlist()

        needle = clean.lower()
        matches: list[WatchlistInstrument] = [
            inst
            for inst in list_watchlist()
            if needle in inst.ticker.lower()
            or needle in inst.company_name.lower()
            or needle in inst.sector.lower()
            or needle in inst.isin.lower()
        ]
        seen_keys = {inst.instrument_key for inst in matches}

        if self.settings.enable_live_network and self.upstox_client.is_available():
            try:
                raw_hits = self.upstox_client.search_instruments(
                    clean,
                    exchanges="NSE",
                    segments="EQ",
                    records=10,
                )
                for raw in raw_hits:
                    inst = instrument_from_search_result(raw)
                    if inst is not None and inst.instrument_key not in seen_keys:
                        seen_keys.add(inst.instrument_key)
                        matches.append(inst)
            except UpstoxError as exc:
                logger.warning("Upstox search_instruments failed for %r: %s", clean, exc)

        return matches

    def fetch_watchlist_quotes(self) -> dict[str, dict[str, Any]]:
        """Fetch batched live quotes for the full watchlist + Nifty 50 with status-aware TTL."""
        cache_key = "quotes:watchlist_and_nifty"
        cached = self.cache.get(cache_key, allow_stale=False)
        if isinstance(cached, dict) and cached:
            return cached

        keys = [inst.instrument_key for inst in list_watchlist()] + [
            NIFTY50_BENCHMARK.instrument_key
        ]
        if self.settings.enable_live_network and self.upstox_client.is_available():
            try:
                ttl = self.settings.quote_ttl_seconds
                try:
                    status_info = self.upstox_client.get_market_status("NSE")
                    if "CLOSED" in str(status_info.get("status", "")).upper():
                        ttl = max(ttl, 1800)
                except UpstoxError:
                    pass
                quotes = self.upstox_client.get_quotes_batch(keys)
                if quotes:
                    self.cache.set(cache_key, quotes, ttl_seconds=ttl)
                    return quotes
            except UpstoxError as exc:
                logger.warning("Batched watchlist quotes fetch failed: %s", exc)

        stale = self.cache.get(cache_key, allow_stale=True)
        return stale if isinstance(stale, dict) else {}

    def fetch_stock_overview(
        self,
        symbol: str,
        *,
        as_of: date | None = None,
    ) -> StockOverview:
        """Fetch profile, live quote, day change, market cap, and P/E in 1 fast cached call."""
        effective_as_of = as_of or date.today()
        instrument = self._resolve_instrument(symbol)
        # Try enriching unknown symbol via Upstox search when live network is enabled
        if (
            get_watchlist_instrument(instrument.ticker) is None
            and self.settings.enable_live_network
            and self.upstox_client.is_available()
        ):
            hits = self.search_nse_instruments(instrument.ticker)
            exact = next(
                (h for h in hits if h.ticker.upper() == instrument.ticker.upper()),
                hits[0] if hits else None,
            )
            if exact is not None:
                instrument = exact

        cache_key = f"overview:{instrument.ticker}:{effective_as_of.isoformat()}"
        cached = self.cache.get(cache_key, allow_stale=False)
        if isinstance(cached, dict):
            try:
                return StockOverview.model_validate(cached)
            except Exception:
                pass

        source: MarketDataSource = "cache"
        last_price: float | None = None
        previous_close: float | None = None
        market_cap_inr_cr: float | None = None
        market_cap_formatted: str | None = None
        pe_ratio: float | None = None
        company_description: str | None = get_company_description(instrument.ticker)
        sector = instrument.sector

        if self.settings.enable_live_network and self.upstox_client.is_available():
            try:
                parallel_data = self.upstox_client.get_stock_overview_parallel(
                    instrument.instrument_key,
                    instrument.isin,
                )
                profile = parallel_data.get("profile") or {}
                quote = parallel_data.get("quote") or {}
                ratios = parallel_data.get("ratios") or {}

                if quote.get("last_price") is not None:
                    last_price = float(quote["last_price"])
                    source = "upstox"
                if quote.get("cp") is not None:
                    previous_close = float(quote["cp"])
                if ratios.get("pe_ratio") is not None:
                    pe_ratio = float(ratios["pe_ratio"])
                    if source == "cache":
                        source = "upstox"
                if profile.get("company_profile"):
                    company_description = str(profile["company_profile"])
                    if source == "cache":
                        source = "upstox"
                if profile.get("sector"):
                    sector = str(profile["sector"])
                if profile.get("market_cap_inr_cr") is not None:
                    market_cap_inr_cr = float(profile["market_cap_inr_cr"])
                if profile.get("market_cap_formatted"):
                    market_cap_formatted = str(profile["market_cap_formatted"])
            except UpstoxError as exc:
                logger.warning("Parallel overview fetch failed for %s: %s", instrument.ticker, exc)

        # Fallback fill from cached snapshots for price / P/E
        snap_candles = self._snapshot_candles(instrument, effective_as_of)
        if last_price is None and snap_candles:
            last_price = snap_candles[-1].close
            if len(snap_candles) >= 2:
                previous_close = snap_candles[-2].close
        if pe_ratio is None:
            snap_fund = self._snapshot_fundamentals(instrument, effective_as_of)
            pe_ratio = snap_fund.pe_ratio

        # Live yfinance fallback if non-watchlist stock or Upstox missed any overview metrics
        if self.settings.enable_live_network and (
            last_price is None
            or pe_ratio is None
            or market_cap_inr_cr is None
            or company_description is None
        ):
            try:
                import yfinance as yf

                ticker_obj = yf.Ticker(instrument.yfinance_symbol)
                info = ticker_obj.info or {}
                if last_price is None:
                    yf_price = _finite_float(
                        info.get("currentPrice") or info.get("regularMarketPrice")
                    )
                    if yf_price is not None:
                        last_price = yf_price
                        source = "yfinance"
                if previous_close is None:
                    previous_close = _finite_float(info.get("previousClose"))
                if pe_ratio is None:
                    pe_ratio = _finite_float(info.get("trailingPE"))
                if company_description is None and info.get("longBusinessSummary"):
                    company_description = str(info["longBusinessSummary"])
                if market_cap_inr_cr is None:
                    raw_mcap = _finite_float(info.get("marketCap"))
                    if raw_mcap is not None and raw_mcap > 0:
                        market_cap_inr_cr = round(raw_mcap / 1e7, 2)
            except Exception as exc:
                logger.debug(
                    "yfinance overview fallback skipped for %s: %s",
                    instrument.ticker,
                    exc,
                )

        if market_cap_formatted is None and market_cap_inr_cr is not None:
            market_cap_formatted = f"{market_cap_inr_cr:,.2f} Cr"

        day_change: float | None = None
        day_change_pct: float | None = None
        if last_price is not None and previous_close is not None and previous_close > 0:
            day_change = round(last_price - previous_close, 2)
            day_change_pct = round((day_change / previous_close) * 100.0, 2)

        overview = StockOverview(
            ticker=instrument.ticker,
            company_name=instrument.company_name,
            instrument_key=instrument.instrument_key,
            sector=sector,
            last_price=round(last_price, 2) if last_price is not None else None,
            previous_close=round(previous_close, 2) if previous_close is not None else None,
            day_change=day_change,
            day_change_pct=day_change_pct,
            market_cap_inr_cr=market_cap_inr_cr,
            market_cap_formatted=market_cap_formatted,
            pe_ratio=pe_ratio,
            company_description=company_description,
            logo_url=get_company_logo_url(instrument.ticker),
            source=source,
            as_of=effective_as_of,
        )
        self.cache.set(
            cache_key,
            overview.model_dump(mode="json"),
            ttl_seconds=self.settings.quote_ttl_seconds,
        )
        return overview
