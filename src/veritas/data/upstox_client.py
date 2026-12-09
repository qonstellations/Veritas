"""Strictly read-only Upstox SDK wrapper with batching, backoff, and 401 cooldown."""

from __future__ import annotations

import calendar
import math
import re
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any, TypeVar

import upstox_client
from upstox_client.rest import ApiException

from veritas.data.cache import TTLCache
from veritas.schemas.market import CandleBar, Fundamentals

T = TypeVar("T")

_IST = timezone(timedelta(hours=5, minutes=30))
_MAX_QUOTE_BATCH = 500
_MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


class UpstoxError(RuntimeError):
    """Base error raised by the read-only Upstox client."""


class UpstoxAuthError(UpstoxError):
    """Raised when Upstox credentials are missing, expired, or in 401 cooldown."""


class UpstoxRateLimitError(UpstoxError):
    """Raised when Upstox rate limits (429 / UDAPI10005) persist after backoff."""


def _unwrap(response: Any) -> Any:
    """Return the .data payload of an SDK response or raw envelope, or response itself."""
    if hasattr(response, "data"):
        return response.data
    if isinstance(response, dict) and "data" in response and "status" in response:
        return response["data"]
    return response


def _as_dict(item: Any) -> dict[str, Any]:
    """Convert an SDK model object or mapping into a plain dict."""
    if isinstance(item, dict):
        return dict(item)
    if hasattr(item, "to_dict"):
        return dict(item.to_dict())
    if hasattr(item, "__dict__"):
        return {
            key.lstrip("_"): value
            for key, value in vars(item).items()
            if not key.startswith("__")
        }
    return {}


def _safe_float(value: Any) -> float | None:
    """Parse numbers or percentage/comma strings cleanly; return None when unavailable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if math.isfinite(num) else None
    text = str(value).strip().replace(",", "")
    if not text or text in {"-", "--", "NA", "N/A", "null", "None"}:
        return None
    if text.endswith("%"):
        text = text[:-1].strip()
    try:
        num = float(text)
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def _parse_candle_date(raw_ts: Any) -> date | None:
    """Convert Upstox candle timestamp (ISO IST string, date, or epoch) to exchange date."""
    if isinstance(raw_ts, datetime):
        return raw_ts.date()
    if isinstance(raw_ts, date):
        return raw_ts
    if isinstance(raw_ts, (int, float)):
        epoch = float(raw_ts)
        if epoch > 1e12:
            epoch /= 1000.0
        return datetime.fromtimestamp(epoch, tz=_IST).date()
    text = str(raw_ts).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _parse_period_end(raw: Any) -> date | None:
    """Parse Upstox statement period labels (e.g. 'Sep 2026', '2026-09-30', 'Q2 FY26')."""
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    for candidate in (text, text[:10]):
        try:
            return date.fromisoformat(candidate)
        except ValueError:
            continue

    ym_match = re.fullmatch(r"(\d{4})-(\d{1,2})", text)
    if ym_match:
        year, month = int(ym_match.group(1)), int(ym_match.group(2))
        if 1 <= month <= 12:
            return date(year, month, calendar.monthrange(year, month)[1])

    mon_year = re.fullmatch(r"([A-Za-z]+)[\s\-']+('?\d{2,4})", text)
    if mon_year:
        month_num = _MONTH_MAP.get(mon_year.group(1).lower())
        year_str = mon_year.group(2).lstrip("'")
        year_num = int(year_str) if len(year_str) == 4 else 2000 + int(year_str)
        if month_num is not None:
            return date(year_num, month_num, calendar.monthrange(year_num, month_num)[1])

    fy_quarter = re.fullmatch(r"Q([1-4])\s*FY\s*'?(\d{2,4})", text, flags=re.IGNORECASE)
    if fy_quarter:
        quarter = int(fy_quarter.group(1))
        fy_raw = int(fy_quarter.group(2))
        fy_end_year = fy_raw if fy_raw >= 1000 else 2000 + fy_raw
        quarter_end = {
            1: (fy_end_year - 1, 6),
            2: (fy_end_year - 1, 9),
            3: (fy_end_year - 1, 12),
            4: (fy_end_year, 3),
        }[quarter]
        year_num, month_num = quarter_end
        return date(year_num, month_num, calendar.monthrange(year_num, month_num)[1])

    return None


def _classify_exception(exc: Exception) -> tuple[str, str]:
    """Classify SDK exception without exposing secrets."""
    status = getattr(exc, "status", None)
    raw_body = getattr(exc, "body", None)
    if isinstance(raw_body, bytes):
        body_text = raw_body.decode("utf-8", errors="replace")
    else:
        body_text = str(raw_body or "")
    combined = f"{body_text} {exc}"

    if (
        status == 401
        or re.search(r"\bUDAPI100050\b", combined)
        or re.search(r"\bUDAPI100016\b", combined)
    ):
        return "auth", "Upstox authentication failed (HTTP 401 / UDAPI100050)"

    if status == 429 or re.search(r"\bUDAPI10005\b", combined):
        return "rate_limit", "Upstox rate limit exceeded (HTTP 429 / UDAPI10005)"

    if status in {500, 502, 503, 504}:
        return "transient", f"Upstox transient server error (HTTP {status})"

    reason = getattr(exc, "reason", None)
    detail = f"HTTP {status} {reason}".strip() if status else exc.__class__.__name__
    return "other", f"Upstox request failed ({detail})"


class ReadOnlyUpstoxClient:
    """Strictly read-only Upstox SDK client reusing a single ApiClient instance."""

    def __init__(
        self,
        access_token: str | None = None,
        *,
        api_client: upstox_client.ApiClient | None = None,
        history_api: Any = None,
        market_quote_api: Any = None,
        instruments_api: Any = None,
        fundamentals_api: Any = None,
        market_timings_api: Any = None,
        news_api: Any = None,
        cache: TTLCache | None = None,
        cooldown_seconds: int = 3600,
        max_retries: int = 2,
        base_backoff_seconds: float = 0.25,
        sleep_fn: Callable[[float], None] | None = None,
        clock_fn: Callable[[], float] | None = None,
    ) -> None:
        token = (access_token or "").strip()
        self._has_token = bool(token)
        self._cache = cache
        self._cooldown_seconds = cooldown_seconds
        self._max_retries = max_retries
        self._base_backoff_seconds = base_backoff_seconds
        self._sleep_fn = sleep_fn
        self._clock_fn = clock_fn
        self._auth_cooldown_until: float | None = None

        if api_client is not None:
            self._api_client: upstox_client.ApiClient | None = api_client
        elif self._has_token:
            configuration = upstox_client.Configuration()
            configuration.access_token = token
            self._api_client = upstox_client.ApiClient(configuration)
        else:
            self._api_client = None

        self._history_api = history_api or (
            upstox_client.HistoryV3Api(self._api_client) if self._api_client else None
        )
        self._market_quote_api = market_quote_api or (
            upstox_client.MarketQuoteV3Api(self._api_client) if self._api_client else None
        )
        self._instruments_api = instruments_api or (
            upstox_client.InstrumentsApi(self._api_client) if self._api_client else None
        )
        self._fundamentals_api = fundamentals_api or (
            upstox_client.FundamentalsApi(self._api_client) if self._api_client else None
        )
        self._market_timings_api = market_timings_api or (
            upstox_client.MarketHolidaysAndTimingsApi(self._api_client)
            if self._api_client
            else None
        )
        self._news_api = news_api or (
            upstox_client.NewsApi(self._api_client) if self._api_client else None
        )

    def __repr__(self) -> str:
        return (
            "ReadOnlyUpstoxClient("
            f"available={self.is_available()}, "
            f"in_auth_cooldown={self.in_auth_cooldown})"
        )

    def _now(self) -> float:
        return float(self._clock_fn() if self._clock_fn is not None else time.time())

    def _sleep(self, seconds: float) -> None:
        if self._sleep_fn is not None:
            self._sleep_fn(seconds)
        else:
            time.sleep(seconds)

    @property
    def in_auth_cooldown(self) -> bool:
        """Return True while the client is suppressing calls after an HTTP 401."""
        return self._auth_cooldown_until is not None and self._now() < self._auth_cooldown_until

    def is_available(self) -> bool:
        """Return True if an SDK client/stub is configured and not in 401 cooldown."""
        has_any_api = any(
            api is not None
            for api in (
                self._api_client,
                self._history_api,
                self._market_quote_api,
                self._instruments_api,
                self._fundamentals_api,
                self._market_timings_api,
                self._news_api,
            )
        )
        return has_any_api and not self.in_auth_cooldown

    def _require_api(self, api: Any, name: str) -> Any:
        if self.in_auth_cooldown:
            raise UpstoxAuthError("Upstox client is in 401 auth cooldown")
        if api is None:
            raise UpstoxAuthError(f"Upstox access token is not configured for {name}")
        return api

    def _call_with_retry(self, fn: Callable[[], T]) -> T:
        if self.in_auth_cooldown:
            raise UpstoxAuthError("Upstox client is in 401 auth cooldown")

        for attempt in range(self._max_retries + 1):
            try:
                return fn()
            except ApiException as exc:
                kind, message = _classify_exception(exc)
                if kind == "auth":
                    self._auth_cooldown_until = self._now() + self._cooldown_seconds
                    raise UpstoxAuthError(message) from exc
                if kind in {"rate_limit", "transient"}:
                    if attempt < self._max_retries:
                        self._sleep(self._base_backoff_seconds * (2**attempt))
                        continue
                    if kind == "rate_limit":
                        raise UpstoxRateLimitError(message) from exc
                    raise UpstoxError(message) from exc
                raise UpstoxError(message) from exc
            except UpstoxError:
                raise
            except Exception as exc:
                kind, message = _classify_exception(exc)
                if kind == "auth":
                    self._auth_cooldown_until = self._now() + self._cooldown_seconds
                    raise UpstoxAuthError(message) from exc
                if kind == "rate_limit" and attempt < self._max_retries:
                    self._sleep(self._base_backoff_seconds * (2**attempt))
                    continue
                if kind == "rate_limit":
                    raise UpstoxRateLimitError(message) from exc
                raise UpstoxError(message) from exc

        raise UpstoxError("Upstox call failed unexpectedly")

    def get_quotes_batch(self, instrument_keys: Sequence[str]) -> dict[str, dict[str, Any]]:
        """Fetch LTP quotes in comma-separated chunks of up to 500 keys per call."""
        api = self._require_api(self._market_quote_api, "MarketQuoteV3Api")
        ordered_keys = list(dict.fromkeys(k.strip() for k in instrument_keys if k and k.strip()))
        if not ordered_keys:
            return {}

        results: dict[str, dict[str, Any]] = {}
        for start in range(0, len(ordered_keys), _MAX_QUOTE_BATCH):
            chunk = ordered_keys[start : start + _MAX_QUOTE_BATCH]
            joined = ",".join(chunk)
            resp = self._call_with_retry(lambda keys=joined: api.get_ltp(instrument_key=keys))
            payload = _unwrap(resp)
            if not isinstance(payload, dict):
                continue
            for raw_key, entry in payload.items():
                entry_dict = _as_dict(entry)
                canonical_key = str(entry_dict.get("instrument_token") or raw_key)
                results[canonical_key] = {
                    "instrument_token": canonical_key,
                    "last_price": _safe_float(entry_dict.get("last_price")),
                    "ltq": entry_dict.get("ltq"),
                    "volume": entry_dict.get("volume"),
                    "cp": _safe_float(entry_dict.get("cp")),
                }
        return results

    def get_market_status(
        self,
        exchange: str = "NSE",
        *,
        use_cache: bool = True,
        ttl_seconds: int = 60,
    ) -> dict[str, Any]:
        """Fetch NSE market status with short optional SQLite TTL caching."""
        clean_exchange = exchange.strip().upper() or "NSE"
        cache_key = f"upstox:market_status:{clean_exchange}"
        if use_cache and self._cache is not None:
            cached = self._cache.get(cache_key)
            if isinstance(cached, dict):
                return cached

        api = self._require_api(self._market_timings_api, "MarketHolidaysAndTimingsApi")
        resp = self._call_with_retry(lambda: api.get_market_status(exchange=clean_exchange))
        data = _as_dict(_unwrap(resp))
        normalized = {
            "exchange": str(data.get("exchange") or clean_exchange),
            "status": str(data.get("status") or "UNKNOWN"),
            "last_updated": data.get("last_updated"),
        }
        if use_cache and self._cache is not None:
            self._cache.set(cache_key, normalized, ttl_seconds=ttl_seconds)
        return normalized

    def get_daily_candles(
        self,
        instrument_key: str,
        from_date: date,
        to_date: date,
    ) -> list[CandleBar]:
        """Fetch daily OHLCV candles, sort ascending chronologically, and bound <= to_date."""
        api = self._require_api(self._history_api, "HistoryV3Api")
        resp = self._call_with_retry(
            lambda: api.get_historical_candle_data1(
                instrument_key,
                "days",
                "1",
                to_date.isoformat(),
                from_date.isoformat(),
            )
        )
        data = _unwrap(resp)
        raw_candles = (
            data.get("candles")
            if isinstance(data, dict)
            else getattr(data, "candles", None)
        )
        if not raw_candles:
            return []

        by_date: dict[date, CandleBar] = {}
        for row in raw_candles:
            if not isinstance(row, (list, tuple)) or len(row) < 6:
                continue
            bar_date = _parse_candle_date(row[0])
            if bar_date is None or bar_date > to_date:
                continue
            o = _safe_float(row[1])
            h = _safe_float(row[2])
            low_val = _safe_float(row[3])
            c = _safe_float(row[4])
            vol = _safe_float(row[5])
            if o is None or h is None or low_val is None or c is None:
                continue
            by_date[bar_date] = CandleBar(
                date=bar_date,
                open=o,
                high=h,
                low=low_val,
                close=c,
                volume=max(0.0, vol if vol is not None else 0.0),
            )

        return [by_date[d] for d in sorted(by_date)]

    def search_instruments(
        self,
        query: str,
        *,
        exchanges: str = "NSE",
        segments: str = "EQ",
        records: int = 10,
    ) -> list[dict[str, Any]]:
        """Search NSE instruments server-side via InstrumentsApi.search_instrument."""
        clean_query = query.strip()
        if not clean_query:
            return []
        api = self._require_api(self._instruments_api, "InstrumentsApi")
        resp = self._call_with_retry(
            lambda: api.search_instrument(
                clean_query,
                exchanges=exchanges,
                segments=segments,
                records=records,
            )
        )
        items = _unwrap(resp) or []
        return [
            d for item in items
            if item is not None and (d := _as_dict(item))
        ]

    def get_instrument_news(
        self,
        instrument_keys: Sequence[str],
        *,
        page_number: int = 1,
        page_size: int = 20,
    ) -> list[dict[str, Any]]:
        """Fetch instrument-scoped news strictly with category='instrument_keys'."""
        keys = [k.strip() for k in instrument_keys if k and k.strip()]
        if not keys:
            return []
        api = self._require_api(self._news_api, "NewsApi")
        resp = self._call_with_retry(
            lambda: api.get_news(
                category="instrument_keys",
                instrument_keys=",".join(keys),
                page_number=page_number,
                page_size=page_size,
            )
        )
        payload = _unwrap(resp)
        if isinstance(payload, dict):
            nested = payload.get("news") or payload.get("items")
            items = nested if isinstance(nested, list) else list(payload.values())
        elif isinstance(payload, list):
            items = payload
        else:
            items = []
        return [d for item in items if item is not None and (d := _as_dict(item))]

    def get_corporate_actions(self, isin: str) -> list[dict[str, Any]]:
        """Fetch official corporate actions (dividends, splits, bonuses) for an ISIN."""
        clean_isin = isin.strip().upper()
        if not clean_isin:
            return []
        api = self._require_api(self._fundamentals_api, "FundamentalsApi")
        resp = self._call_with_retry(lambda: api.get_corporate_actions(clean_isin))
        payload = _unwrap(resp) or []
        if not isinstance(payload, list):
            return []
        return [d for item in payload if item is not None and (d := _as_dict(item))]

    def _safe_fundamentals_call(self, fn: Callable[[], Any]) -> Any:
        try:
            return self._call_with_retry(fn)
        except (UpstoxAuthError, UpstoxRateLimitError):
            raise
        except UpstoxError:
            return None

    def get_fundamentals(self, isin: str, as_of: date) -> Fundamentals:
        """Fetch key ratios, quarterly income statement, and balance sheet bounded <= as_of."""
        api = self._require_api(self._fundamentals_api, "FundamentalsApi")

        ratios_resp = self._safe_fundamentals_call(lambda: api.get_key_ratios(isin))
        income_resp = self._safe_fundamentals_call(
            lambda: api.get_income_statement(isin, type="consolidated", time_period="quarterly")
        )
        balance_resp = self._safe_fundamentals_call(
            lambda: api.get_balance_sheet(isin, type="consolidated")
        )

        pe_ratio = _extract_pe_ratio(ratios_resp)
        rev_growth, net_margin, income_period = _extract_income_metrics(income_resp, as_of)
        debt_to_equity, bs_period = _extract_balance_metrics(balance_resp, as_of)

        valid_periods = [p for p in (income_period, bs_period) if p is not None]
        period_ended = max(valid_periods) if valid_periods else None

        return Fundamentals(
            pe_ratio=pe_ratio,
            revenue_growth_yoy_pct=rev_growth,
            net_margin_pct=net_margin,
            debt_to_equity=debt_to_equity,
            period_ended=period_ended,
        )

    def get_company_profile(self, isin: str) -> dict[str, Any]:
        """Fetch company profile, sector, and reported market cap for an ISIN."""
        api = self._require_api(self._fundamentals_api, "FundamentalsApi")
        resp = self._safe_fundamentals_call(lambda: api.get_company_profile(isin))
        data = _as_dict(_unwrap(resp))
        if not data:
            return {}
        mcap_block = _as_dict(data.get("sector_market_cap_inr"))
        return {
            "company_profile": str(data.get("company_profile") or "").strip() or None,
            "sector": str(data.get("sector") or "").strip() or None,
            "market_cap_inr_cr": _safe_float(mcap_block.get("value")),
            "market_cap_formatted": str(mcap_block.get("formatted") or "").strip() or None,
        }

    def get_key_ratios_summary(self, isin: str) -> dict[str, float | None]:
        """Fetch key valuation ratios (including trailing P/E) for an ISIN."""
        api = self._require_api(self._fundamentals_api, "FundamentalsApi")
        ratios_resp = self._safe_fundamentals_call(lambda: api.get_key_ratios(isin))
        return {"pe_ratio": _extract_pe_ratio(ratios_resp)}

    def get_stock_overview_parallel(
        self,
        instrument_key: str,
        isin: str,
    ) -> dict[str, Any]:
        """Fetch Upstox company profile, live LTP quote, and key ratios in parallel."""
        profile: dict[str, Any] = {}
        quote: dict[str, Any] = {}
        ratios: dict[str, Any] = {}

        def _fetch_profile() -> dict[str, Any]:
            return self.get_company_profile(isin) if isin and isin != "NIFTY50" else {}

        def _fetch_quote() -> dict[str, Any]:
            return self.get_quotes_batch([instrument_key]).get(instrument_key, {})

        def _fetch_ratios() -> dict[str, Any]:
            return self.get_key_ratios_summary(isin) if isin and isin != "NIFTY50" else {}

        with ThreadPoolExecutor(max_workers=3) as pool:
            fut_profile = pool.submit(_fetch_profile)
            fut_quote = pool.submit(_fetch_quote)
            fut_ratios = pool.submit(_fetch_ratios)

            for label, fut in (
                ("profile", fut_profile),
                ("quote", fut_quote),
                ("ratios", fut_ratios),
            ):
                try:
                    res = fut.result()
                except UpstoxAuthError:
                    raise
                except UpstoxError:
                    res = {}
                if label == "profile":
                    profile = res
                elif label == "quote":
                    quote = res
                else:
                    ratios = res

        return {
            "profile": profile,
            "quote": quote,
            "ratios": ratios,
        }


def _extract_pe_ratio(ratios_resp: Any) -> float | None:
    items = _unwrap(ratios_resp)
    if not isinstance(items, Iterable) or isinstance(items, (str, bytes, dict)):
        return None

    fallback_pe: float | None = None
    for raw in items:
        item = _as_dict(raw)
        name = str(item.get("name") or "").strip()
        if name == "P/E":
            return _safe_float(item.get("company_value"))
        if name.upper() in {"P/E", "PE", "P/E RATIO"} and fallback_pe is None:
            fallback_pe = _safe_float(item.get("company_value"))
    return fallback_pe


def _parse_history_series(history: Any, as_of: date) -> list[tuple[date, float, float | None]]:
    """Return sorted (period_date, value, change_pct) tuples strictly <= as_of."""
    if not isinstance(history, list):
        return []
    parsed: list[tuple[date, float, float | None]] = []
    for raw in history:
        item = _as_dict(raw)
        period_date = _parse_period_end(item.get("period"))
        value = _safe_float(item.get("value"))
        if period_date is None or period_date > as_of or value is None:
            continue
        parsed.append((period_date, value, _safe_float(item.get("change"))))
    parsed.sort(key=lambda entry: entry[0], reverse=True)
    return parsed


def _extract_income_metrics(
    income_resp: Any,
    as_of: date,
) -> tuple[float | None, float | None, date | None]:
    data = _as_dict(_unwrap(income_resp))
    entries = data.get("income_statement") or []
    if not isinstance(entries, list):
        return None, None, None

    by_category: dict[str, list[tuple[date, float, float | None]]] = {}
    for raw_entry in entries:
        entry = _as_dict(raw_entry)
        cat = str(entry.get("category") or "").strip().lower().replace(" ", "_")
        if not cat:
            continue
        series = _parse_history_series(entry.get("history"), as_of)
        if series:
            by_category[cat] = series

    rev_series = (
        by_category.get("revenue")
        or by_category.get("total_revenue")
        or by_category.get("sales")
        or []
    )
    profit_series = (
        by_category.get("net_profit")
        or by_category.get("profit_after_tax")
        or by_category.get("pat")
        or []
    )

    latest_period: date | None = None
    if rev_series:
        latest_period = rev_series[0][0]
    elif profit_series:
        latest_period = profit_series[0][0]

    rev_growth: float | None = None
    if rev_series:
        latest_date, latest_rev, latest_change = rev_series[0]
        prior_year_rev = next(
            (
                val
                for dt, val, _ in rev_series[1:]
                if 330 <= (latest_date - dt).days <= 400 and val > 0
            ),
            None,
        )
        if prior_year_rev is not None:
            rev_growth = round(((latest_rev - prior_year_rev) / prior_year_rev) * 100.0, 2)
        elif latest_change is not None:
            rev_growth = round(latest_change, 2)

    net_margin: float | None = None
    if rev_series and profit_series:
        rev_by_date = {dt: val for dt, val, _ in rev_series}
        for dt, profit_val, _ in profit_series:
            rev_val = rev_by_date.get(dt)
            if rev_val is not None and rev_val > 0:
                net_margin = round((profit_val / rev_val) * 100.0, 2)
                break

    return rev_growth, net_margin, latest_period


def _extract_balance_metrics(
    balance_resp: Any,
    as_of: date,
) -> tuple[float | None, date | None]:
    data = _as_dict(_unwrap(balance_resp))
    if not data:
        return None, None

    valid_periods: list[date] = []
    history = data.get("history") or []
    debt_to_equity: float | None = None

    valid_history: list[tuple[date, dict[str, Any]]] = []
    if isinstance(history, list):
        for raw_item in history:
            item = _as_dict(raw_item)
            period_date = _parse_period_end(item.get("period"))
            if period_date is not None and period_date <= as_of:
                valid_history.append((period_date, item))
                valid_periods.append(period_date)

    valid_history.sort(key=lambda pair: pair[0], reverse=True)
    if valid_history:
        _, latest_item = valid_history[0]
        direct_de = _safe_float(latest_item.get("debt_to_equity"))
        if direct_de is not None:
            debt_to_equity = round(direct_de, 2)
        else:
            debt_val = _safe_float(latest_item.get("total_debt"))
            equity_val = _safe_float(
                latest_item.get("total_equity") or latest_item.get("shareholders_equity")
            )
            if debt_val is not None and equity_val is not None and equity_val > 0:
                debt_to_equity = round(debt_val / equity_val, 2)

    full_statement = data.get("full_statement") or []
    if debt_to_equity is None and isinstance(full_statement, list):
        debt_series: list[tuple[date, float, float | None]] = []
        equity_series: list[tuple[date, float, float | None]] = []
        for raw_line in full_statement:
            line = _as_dict(raw_line)
            label = str(line.get("particular") or line.get("category") or "").strip().lower()
            series = _parse_history_series(line.get("history"), as_of)
            if not series:
                continue
            valid_periods.extend(dt for dt, _, _ in series)
            if any(tok in label for tok in ("total debt", "borrowings", "debt")):
                debt_series = debt_series or series
            elif any(
                tok in label
                for tok in (
                    "total equity",
                    "shareholders fund",
                    "shareholders' equity",
                    "net worth",
                )
            ):
                equity_series = equity_series or series

        if debt_series and equity_series:
            equity_by_date = {dt: val for dt, val, _ in equity_series}
            for dt, debt_val, _ in debt_series:
                eq_val = equity_by_date.get(dt)
                if eq_val is not None and eq_val > 0:
                    debt_to_equity = round(debt_val / eq_val, 2)
                    break

    latest_period = max(valid_periods) if valid_periods else None
    return debt_to_equity, latest_period
