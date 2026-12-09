"""Multi-source news/RSS ingestion, strict source-tier allowlist, and seed loaders."""

from __future__ import annotations

import hashlib
import html
import io
import json
import logging
import re
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import feedparser
import httpx

from veritas.config import Settings, get_settings
from veritas.data.cache import TTLCache
from veritas.data.upstox_client import ReadOnlyUpstoxClient
from veritas.data.watchlist import (
    NIFTY50_BENCHMARK,
    build_instrument_for_symbol,
    get_watchlist_instrument,
    is_benchmark_identifier,
)
from veritas.schemas.evidence import (
    DocType,
    EvidenceChunk,
    SourceTier,
    normalize_utc_datetime,
)
from veritas.schemas.market import WatchlistInstrument

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_FILINGS_PATH = _REPO_ROOT / "data" / "filings" / "watchlist_filings.json"
_DEFAULT_SEED_NEWS_PATH = _REPO_ROOT / "data" / "historical_news" / "seed_news.json"

RssFetcher = Callable[[str], str | bytes]
YFinanceNewsFetcher = Callable[[str], list[dict[str, Any]]]


@dataclass(frozen=True)
class RssFeedSpec:
    """Configuration for a direct financial or macro RSS endpoint."""

    feed_kind: str
    url: str
    source_name: str
    doc_type: DocType


DIRECT_RSS_FEEDS: tuple[RssFeedSpec, ...] = (
    RssFeedSpec(
        feed_kind="rss_et_markets",
        url="https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
        source_name="Economic Times",
        doc_type="news_article",
    ),
    RssFeedSpec(
        feed_kind="rss_livemint_markets",
        url="https://www.livemint.com/rss/markets",
        source_name="Livemint",
        doc_type="news_article",
    ),
    RssFeedSpec(
        feed_kind="rss_rbi_press",
        url="https://www.rbi.org.in/pressreleases_rss.xml",
        source_name="Reserve Bank of India (RBI)",
        doc_type="macro_release",
    ),
)

_ALLOWED_RSS_FEED_HOSTS: frozenset[str] = frozenset(
    {
        "news.google.com",
        "economictimes.indiatimes.com",
        "livemint.com",
        "rbi.org.in",
    }
)

_TIER_1_DOMAINS: frozenset[str] = frozenset(
    {
        "nseindia.com",
        "bseindia.com",
        "rbi.org.in",
        "sebi.gov.in",
        "mca.gov.in",
        "mospi.gov.in",
        "finmin.nic.in",
        "hdfcbank.com",
        "icicibank.com",
        "tcs.com",
        "infosys.com",
        "ril.com",
        "larsentoubro.com",
        "airtel.in",
        "itcportal.com",
        "hul.co.in",
        "sunpharma.com",
    }
)

_TIER_2_DOMAINS: frozenset[str] = frozenset(
    {
        "economictimes.indiatimes.com",
        "economictimes.com",
        "livemint.com",
        "business-standard.com",
        "moneycontrol.com",
        "reuters.com",
        "ptinews.com",
        "cnbctv18.com",
        "financialexpress.com",
        "bloombergquint.com",
        "bqprime.com",
        "ndtvprofit.com",
        "thehindubusinessline.com",
        "finance.yahoo.com",
        "upstox.com",
    }
)

_AGGREGATOR_DOMAINS: frozenset[str] = frozenset({"news.google.com"})

_UNTRUSTED_DOMAINS: frozenset[str] = frozenset(
    {
        "t.me",
        "telegram.me",
        "telegram.org",
        "whatsapp.com",
        "chat.whatsapp.com",
        "reddit.com",
        "redd.it",
        "x.com",
        "twitter.com",
        "medium.com",
        "substack.com",
        "blogspot.com",
        "wordpress.com",
        "youtube.com",
        "youtu.be",
        "discord.gg",
        "discord.com",
        "quora.com",
    }
)

_TIER_1_PUBLISHERS: frozenset[str] = frozenset(
    {
        "nse",
        "nse india",
        "national stock exchange",
        "nse corporate filing",
        "bse",
        "bse india",
        "bombay stock exchange",
        "bse corporate filing",
        "rbi",
        "reserve bank of india",
        "reserve bank of india (rbi)",
        "sebi",
        "securities and exchange board of india",
        "upstox_corporate_action",
        "upstox corporate action",
        "upstox corporate actions",
        "official filing",
        "company filing",
    }
)

_TIER_2_PUBLISHERS: frozenset[str] = frozenset(
    {
        "economic times",
        "the economic times",
        "et markets",
        "etmarkets",
        "livemint",
        "livemint.com",
        "mint",
        "business standard",
        "business-standard",
        "moneycontrol",
        "moneycontrol.com",
        "reuters",
        "reuters india",
        "pti",
        "pti news",
        "press trust of india",
        "cnbc-tv18",
        "cnbc tv18",
        "cnbctv18",
        "financial express",
        "the financial express",
        "bloombergquint",
        "bq prime",
        "ndtv profit",
        "hindu businessline",
        "the hindu businessline",
        "businessline",
        "yahoo finance",
        "yahoo! finance",
        "upstox news",
    }
)

_UNTRUSTED_SOURCE_RE = re.compile(
    r"(?<![a-z0-9])("
    r"telegram|whatsapp|reddit|twitter|x\.com|forum|forums|blog|blogs|"
    r"rumour|rumor|anonymous|tip|tips|forward|forwarded|discord|"
    r"youtube|substack|medium|unverified|leaked|insider"
    r")(?![a-z0-9])",
    re.IGNORECASE,
)

_DOMAIN_PUBLISHER_NAMES: dict[str, str] = {
    "nseindia.com": "NSE Corporate Filing",
    "bseindia.com": "BSE Corporate Filing",
    "rbi.org.in": "Reserve Bank of India (RBI)",
    "sebi.gov.in": "SEBI",
    "economictimes.indiatimes.com": "Economic Times",
    "economictimes.com": "Economic Times",
    "livemint.com": "Livemint",
    "business-standard.com": "Business Standard",
    "moneycontrol.com": "Moneycontrol",
    "reuters.com": "Reuters",
    "ptinews.com": "PTI",
    "cnbctv18.com": "CNBC-TV18",
    "financialexpress.com": "Financial Express",
    "bloombergquint.com": "BloombergQuint",
    "bqprime.com": "NDTV Profit",
    "ndtvprofit.com": "NDTV Profit",
    "thehindubusinessline.com": "Hindu BusinessLine",
    "finance.yahoo.com": "Yahoo Finance",
    "upstox.com": "Upstox News",
}

_TICKER_ALIASES: dict[str, tuple[str, ...]] = {
    "HDFCBANK": ("HDFC Bank",),
    "ICICIBANK": ("ICICI Bank",),
    "TCS": ("Tata Consultancy Services", "Tata Consultancy"),
    "INFY": ("Infosys",),
    "RELIANCE": ("Reliance Industries", "Reliance Jio", "Reliance Retail", "Reliance"),
    "LT": ("Larsen & Toubro", "Larsen and Toubro", "L&T"),
    "BHARTIARTL": ("Bharti Airtel", "Airtel"),
    "ITC": ("ITC",),
    "HINDUNILVR": ("Hindustan Unilever", "HUL"),
    "SUNPHARMA": ("Sun Pharma", "Sun Pharmaceutical"),
}

_MACRO_KEYWORDS: tuple[str, ...] = (
    "rbi",
    "reserve bank of india",
    "monetary policy",
    "mpc",
    "repo rate",
    "inflation",
    "cpi",
    "gdp",
    "liquidity",
    "sebi",
    "nifty 50",
    "nifty50",
    "bank credit",
    "fpi",
    "sovereign yield",
)

_TRACKING_QUERY_PARAMS: frozenset[str] = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "fbclid",
        "gclid",
        "oc",
        "ref",
    }
)

_TIER_RANK: dict[SourceTier, int] = {
    "tier_1_verified": 3,
    "tier_2_media": 2,
    "tier_3_unverified": 1,
}

_DATE_FORMATS: tuple[str, ...] = (
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%Y-%m-%d",
    "%d %b %Y",
    "%d %B %Y",
    "%d %b, %Y",
    "%d %B, %Y",
    "%b %d, %Y",
    "%B %d, %Y",
)

_BLOCK_TAGS: frozenset[str] = frozenset(
    {
        "a",
        "br",
        "div",
        "font",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "li",
        "p",
        "span",
        "td",
        "th",
        "tr",
    }
)


class _HTMLTextExtractor(HTMLParser):
    """Minimal HTML-to-text extractor skipping script/style blocks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in {"script", "style"}:
            self._skip_depth += 1
        elif lower in _BLOCK_TAGS and self._skip_depth == 0:
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in {"script", "style"} and self._skip_depth > 0:
            self._skip_depth -= 1
        elif lower in _BLOCK_TAGS and self._skip_depth == 0:
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    def get_text(self) -> str:
        return "".join(self._parts)


def strip_html(raw_html: str) -> str:
    """Strip HTML tags, scripts/styles, and encoded entities into clean plain text."""
    if not raw_html:
        return ""

    def _extract_once(text: str) -> str:
        extractor = _HTMLTextExtractor()
        extractor.feed(text)
        extractor.close()
        return extractor.get_text()

    cleaned = _extract_once(raw_html)
    unescaped = html.unescape(cleaned)
    if "<" in unescaped and ">" in unescaped:
        unescaped = _extract_once(unescaped)
    unescaped = re.sub(r"<[^>]*>", " ", unescaped)
    return re.sub(r"\s+", " ", unescaped).strip()


def end_of_day_utc(as_of: date) -> datetime:
    """Return inclusive end-of-day UTC boundary for strict <= as_of filtering."""
    return datetime(as_of.year, as_of.month, as_of.day, 23, 59, 59, 999999, tzinfo=UTC)


def _matches_domain(host: str, domains: frozenset[str]) -> bool:
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def _extract_url_host(url: str | None) -> tuple[str | None, bool]:
    """Return (normalized_host, is_valid_http_url). Non-http schemes fail closed."""
    if not url:
        return None, True
    candidate = url.strip()
    if not candidate:
        return None, True

    parsed = urlparse(
        candidate if "://" in candidate or ":" in candidate else f"https://{candidate}"
    )
    if parsed.scheme and parsed.scheme.lower() not in {"http", "https"}:
        return None, False
    if not parsed.hostname:
        return None, False
    return parsed.hostname.lower().rstrip("."), True


def classify_source_tier(source_name: str, url: str | None = None) -> SourceTier:
    """Classify provenance strictly against verified exchange/regulator and media allowlists."""
    clean_source = re.sub(r"\s+", " ", (source_name or "").strip().lower())
    if _UNTRUSTED_SOURCE_RE.search(clean_source):
        return "tier_3_unverified"

    host, valid_scheme = _extract_url_host(url)
    if not valid_scheme:
        return "tier_3_unverified"

    if host is not None:
        if _matches_domain(host, _UNTRUSTED_DOMAINS):
            return "tier_3_unverified"
        if not _matches_domain(host, _AGGREGATOR_DOMAINS):
            if _matches_domain(host, _TIER_1_DOMAINS):
                return "tier_1_verified"
            if _matches_domain(host, _TIER_2_DOMAINS):
                return "tier_2_media"
            return "tier_3_unverified"

    if clean_source in _TIER_1_PUBLISHERS:
        return "tier_1_verified"
    if clean_source in _TIER_2_PUBLISHERS:
        return "tier_2_media"
    return "tier_3_unverified"


def _publisher_from_url(url: str | None) -> str | None:
    host, valid = _extract_url_host(url)
    if not valid or host is None or _matches_domain(host, _AGGREGATOR_DOMAINS):
        return None
    for domain, label in _DOMAIN_PUBLISHER_NAMES.items():
        if host == domain or host.endswith(f".{domain}"):
            return label
    return host.removeprefix("www.")


def _normalize_url(url: str | None) -> str | None:
    if not url:
        return None
    candidate = url.strip()
    if not candidate:
        return None
    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_QUERY_PARAMS
    ]
    query = urlencode(sorted(filtered_query))
    clean_path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            clean_path,
            "",
            query,
            "",
        )
    )


def _parse_utc_datetime(raw: Any) -> datetime | None:
    """Parse ISO, RFC 2822, epoch, struct_time, or Indian date formats into UTC."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, datetime):
        return normalize_utc_datetime(raw)
    if isinstance(raw, date):
        return datetime(raw.year, raw.month, raw.day, tzinfo=UTC)
    if isinstance(raw, (int, float)):
        epoch = float(raw)
        if epoch > 1e12:
            epoch /= 1000.0
        try:
            return datetime.fromtimestamp(epoch, tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    if hasattr(raw, "tm_year") and hasattr(raw, "tm_mon") and hasattr(raw, "tm_mday"):
        return datetime(
            int(raw.tm_year),
            int(raw.tm_mon),
            int(raw.tm_mday),
            int(getattr(raw, "tm_hour", 0)),
            int(getattr(raw, "tm_min", 0)),
            int(getattr(raw, "tm_sec", 0)),
            tzinfo=UTC,
        )

    text = str(raw).strip()
    if not text:
        return None

    iso_candidate = f"{text[:-1]}+00:00" if text.endswith("Z") else text
    try:
        return normalize_utc_datetime(datetime.fromisoformat(iso_candidate))
    except ValueError:
        pass

    try:
        dt = parsedate_to_datetime(text)
        return normalize_utc_datetime(dt)
    except (TypeError, ValueError, IndexError):
        pass

    for fmt in _DATE_FORMATS:
        try:
            parsed_dt = datetime.strptime(text, fmt)
            return parsed_dt.replace(tzinfo=UTC)
        except ValueError:
            continue

    return None


def split_date_range_monthly(
    start_date: date,
    end_date: date,
    *,
    window_days: int = 30,
) -> list[tuple[date, date]]:
    """Split ranges longer than 30 days into contiguous <=30-day sub-windows."""
    normalized_start = min(start_date, end_date)
    if (end_date - normalized_start).days <= window_days:
        return [(normalized_start, end_date)]

    windows: list[tuple[date, date]] = []
    cursor = normalized_start
    step = max(1, window_days - 1)
    while cursor <= end_date:
        window_end = min(cursor + timedelta(days=step), end_date)
        windows.append((cursor, window_end))
        cursor = window_end + timedelta(days=1)
    return windows


def build_google_news_rss_url(
    query: str,
    *,
    as_of: date | None = None,
    start_date: date | None = None,
    lookback_days: int = 30,
) -> str:
    """Build a date-bounded Google News India RSS search URL without hitting article pages."""
    clean_query = " ".join(query.split())
    if not clean_query:
        raise ValueError("query must not be empty")
    if as_of is not None:
        resolved_start = (
            min(start_date, as_of)
            if start_date is not None
            else (as_of - timedelta(days=max(1, lookback_days)))
        )
        after_date = resolved_start.isoformat()
        before_date = (as_of + timedelta(days=1)).isoformat()
        clean_query = f"{clean_query} after:{after_date} before:{before_date}"

    params = urlencode(
        {
            "q": clean_query,
            "hl": "en-IN",
            "gl": "IN",
            "ceid": "IN:en",
        },
        safe=":",
    )
    return f"https://news.google.com/rss/search?{params}"


def default_rss_fetcher(url: str) -> bytes:
    """Fetch raw XML bytes from allowlisted RSS feed endpoints only (never article links)."""
    host, valid = _extract_url_host(url)
    if not valid or host is None or not _matches_domain(host, _ALLOWED_RSS_FEED_HOSTS):
        raise ValueError(f"Refusing RSS fetch from non-allowlisted URL: {url}")

    response = httpx.get(
        url,
        timeout=8.0,
        follow_redirects=True,
        headers={"User-Agent": "VERITAS-Research/0.1 (educational-research)"},
    )
    response.raise_for_status()
    return response.content


def default_yfinance_news_fetcher(symbol: str) -> list[dict[str, Any]]:
    """Fetch ticker news summaries via yfinance without scraping external article pages."""
    import yfinance as yf

    ticker_obj = yf.Ticker(symbol)
    raw_news = ticker_obj.news or []
    return [dict(item) for item in raw_news if isinstance(item, dict)]


def _normalize_seed_ticker(ticker: str | None) -> str | None:
    if not ticker or not ticker.strip():
        return None
    matched = get_watchlist_instrument(ticker)
    if matched is not None:
        return matched.ticker.upper()
    return ticker.strip().upper().removesuffix(".NS")


def _load_seed_json_chunks(
    path: Path,
    *,
    ticker: str | None = None,
    as_of: date | None = None,
    include_macro: bool = True,
) -> list[EvidenceChunk]:
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return []

    target = _normalize_seed_ticker(ticker)
    cutoff = end_of_day_utc(as_of) if as_of is not None else None
    allowed_tickers = (
        {target, "MACRO", "NIFTY50"}
        if target and include_macro
        else ({target} if target else None)
    )

    chunks: list[EvidenceChunk] = []
    for item in raw:
        chunk = EvidenceChunk.model_validate(item)
        if cutoff is not None and chunk.published_at > cutoff:
            continue
        if allowed_tickers is not None and chunk.ticker.upper() not in allowed_tickers:
            continue
        chunks.append(chunk)

    chunks.sort(key=lambda c: c.published_at, reverse=True)
    return chunks


def load_filing_chunks(
    ticker: str | None = None,
    as_of: date | None = None,
    *,
    filings_path: Path | str | None = None,
    include_macro: bool = True,
) -> list[EvidenceChunk]:
    """Load curated tier_1_verified filing chunks bounded strictly <= end_of_day(as_of)."""
    path = Path(filings_path) if filings_path else _DEFAULT_FILINGS_PATH
    return _load_seed_json_chunks(
        path,
        ticker=ticker,
        as_of=as_of,
        include_macro=include_macro,
    )


def load_historical_seed_chunks(
    ticker: str | None = None,
    as_of: date | None = None,
    *,
    seed_path: Path | str | None = None,
    include_macro: bool = True,
) -> list[EvidenceChunk]:
    """Load dated historical news seed chunks bounded strictly <= end_of_day(as_of)."""
    path = Path(seed_path) if seed_path else _DEFAULT_SEED_NEWS_PATH
    return _load_seed_json_chunks(
        path,
        ticker=ticker,
        as_of=as_of,
        include_macro=include_macro,
    )


def _deterministic_ids(
    ticker: str,
    ingested_via: str,
    source_name: str,
    title: str,
    url: str | None,
    published_at: datetime,
) -> tuple[str, str]:
    norm_url = _normalize_url(url) or ""
    norm_title = re.sub(r"\s+", " ", title.lower()).strip()
    key_part = norm_url or norm_title
    seed = (
        f"{ticker.upper()}|{ingested_via}|{source_name.lower()}|"
        f"{key_part}|{published_at.isoformat()}"
    )
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
    doc_id = f"{ticker.lower()}_{ingested_via}_{digest}"
    chunk_id = f"{ticker.upper()}_{ingested_via}_{digest}_c1"
    return doc_id, chunk_id


def _build_passage_text(clean_title: str, clean_summary: str) -> str:
    if not clean_summary:
        return clean_title
    if clean_title.lower() in clean_summary.lower():
        return clean_summary
    return f"{clean_title}. {clean_summary}"


def _make_evidence_chunk(
    *,
    ticker: str,
    doc_type: DocType,
    title: str,
    source_name: str,
    source_tier: SourceTier,
    url: str | None,
    published_at: datetime,
    ingested_via: str,
    passage_text: str,
) -> EvidenceChunk:
    doc_id, chunk_id = _deterministic_ids(
        ticker,
        ingested_via,
        source_name,
        title,
        url,
        published_at,
    )
    return EvidenceChunk(
        chunk_id=chunk_id,
        doc_id=doc_id,
        ticker=ticker,
        doc_type=doc_type,
        title=title,
        source_name=source_name,
        source_tier=source_tier,
        url=url,
        published_at=published_at,
        ingested_via=ingested_via,
        passage_text=passage_text,
        security_flags=[],
    )


def _build_relevance_patterns(
    instrument: WatchlistInstrument,
) -> tuple[list[re.Pattern[str]], list[re.Pattern[str]]]:
    """Compile word-boundary regexes for stock keywords and macro terms."""
    terms: list[str] = [instrument.ticker]
    clean_company = re.sub(
        r"\b(Ltd\.?|Limited)\b",
        "",
        instrument.company_name,
        flags=re.IGNORECASE,
    ).strip()
    if clean_company:
        terms.append(clean_company)
    terms.extend(_TICKER_ALIASES.get(instrument.ticker.upper(), ()))

    stock_patterns = [
        re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE)
        for term in dict.fromkeys(t.strip() for t in terms if t and t.strip())
    ]
    macro_patterns = [
        re.compile(rf"(?<![A-Za-z0-9]){re.escape(kw)}(?![A-Za-z0-9])", re.IGNORECASE)
        for kw in _MACRO_KEYWORDS
    ]
    return stock_patterns, macro_patterns


def _is_relevant_to_instrument(
    text: str,
    instrument: WatchlistInstrument,
    doc_type: DocType,
    stock_patterns: Sequence[re.Pattern[str]],
    macro_patterns: Sequence[re.Pattern[str]],
) -> bool:
    if instrument.ticker.upper() in {"MACRO", "NIFTY50"}:
        return any(p.search(text) for p in macro_patterns) or any(
            p.search(text) for p in stock_patterns
        )
    if any(p.search(text) for p in stock_patterns):
        return True
    if doc_type == "macro_release":
        return any(p.search(text) for p in macro_patterns)
    return False


def _deduplicate_chunks(chunks: Sequence[EvidenceChunk]) -> list[EvidenceChunk]:
    """Deduplicate by normalized URL and normalized (title, date), preferring higher trust."""
    kept: list[EvidenceChunk] = []
    by_url: dict[str, int] = {}
    by_title_date: dict[tuple[str, str], int] = {}

    def _is_better(candidate: EvidenceChunk, existing: EvidenceChunk) -> bool:
        cand_rank = _TIER_RANK[candidate.source_tier]
        exist_rank = _TIER_RANK[existing.source_tier]
        if cand_rank != exist_rank:
            return cand_rank > exist_rank
        return len(candidate.passage_text) > len(existing.passage_text)

    for chunk in chunks:
        norm_url = _normalize_url(chunk.url)
        norm_title = re.sub(r"[^a-z0-9]+", " ", chunk.title.lower()).strip()
        title_date_key = (norm_title, chunk.published_at.date().isoformat())

        existing_idx: int | None = None
        if norm_url and norm_url in by_url:
            existing_idx = by_url[norm_url]
        elif norm_title and title_date_key in by_title_date:
            existing_idx = by_title_date[title_date_key]

        if existing_idx is not None:
            if _is_better(chunk, kept[existing_idx]):
                kept[existing_idx] = chunk
                if norm_url:
                    by_url[norm_url] = existing_idx
                if norm_title:
                    by_title_date[title_date_key] = existing_idx
            continue

        idx = len(kept)
        kept.append(chunk)
        if norm_url:
            by_url[norm_url] = idx
        if norm_title:
            by_title_date[title_date_key] = idx

    return kept


class NewsSourceFetcher:
    """Resilient multi-source news, RSS, and Upstox corporate-action ingestion."""

    def __init__(
        self,
        settings: Settings | None = None,
        cache: TTLCache | None = None,
        upstox_client: ReadOnlyUpstoxClient | None = None,
        rss_fetcher: RssFetcher | None = None,
        yfinance_news_fetcher: YFinanceNewsFetcher | None = None,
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
        self.rss_fetcher: RssFetcher = rss_fetcher or default_rss_fetcher
        self.yfinance_news_fetcher: YFinanceNewsFetcher = (
            yfinance_news_fetcher or default_yfinance_news_fetcher
        )

    def _resolve_instrument(
        self,
        ticker_or_instrument: str | WatchlistInstrument,
    ) -> WatchlistInstrument:
        if isinstance(ticker_or_instrument, WatchlistInstrument):
            return ticker_or_instrument
        identifier = ticker_or_instrument.strip()
        if not identifier:
            raise ValueError("ticker_or_instrument must not be empty")
        if identifier.upper() == "MACRO":
            return WatchlistInstrument(
                ticker="MACRO",
                company_name="India Macro & RBI Policy",
                instrument_key="MACRO",
                isin="MACRO",
                sector="Macro",
                yfinance_symbol="^NSEI",
            )
        if is_benchmark_identifier(identifier):
            return NIFTY50_BENCHMARK
        return get_watchlist_instrument(identifier) or build_instrument_for_symbol(identifier)

    def _cache_key(self, ticker: str, as_of: date, feed_kind: str) -> str:
        return f"news:{ticker.upper()}:{as_of.isoformat()}:{feed_kind}"

    def _load_cached(
        self,
        cache_key: str,
        cutoff: datetime,
        *,
        allow_stale: bool,
    ) -> list[EvidenceChunk] | None:
        cached = self.cache.get(cache_key, allow_stale=allow_stale)
        if not isinstance(cached, list):
            return None
        chunks: list[EvidenceChunk] = []
        for item in cached:
            try:
                chunk = EvidenceChunk.model_validate(item)
            except Exception:
                continue
            if chunk.published_at <= cutoff:
                chunks.append(chunk)
        return chunks

    def _store_cached(self, cache_key: str, chunks: Sequence[EvidenceChunk]) -> None:
        self.cache.set(
            cache_key,
            [chunk.model_dump(mode="json") for chunk in chunks],
            ttl_seconds=self.settings.rss_ttl_seconds,
        )

    def _with_ttl_cache(
        self,
        instrument: WatchlistInstrument,
        as_of: date,
        feed_kind: str,
        fetch_fn: Callable[[], list[EvidenceChunk]],
    ) -> list[EvidenceChunk]:
        cache_key = self._cache_key(instrument.ticker, as_of, feed_kind)
        cutoff = end_of_day_utc(as_of)

        fresh = self._load_cached(cache_key, cutoff, allow_stale=False)
        if fresh is not None:
            return fresh

        if not self.settings.enable_live_network:
            stale = self._load_cached(cache_key, cutoff, allow_stale=True)
            return stale or []

        try:
            chunks = [c for c in fetch_fn() if c.published_at <= cutoff]
        except Exception as exc:
            logger.warning(
                "News source %s failed for %s: %s",
                feed_kind,
                instrument.ticker,
                exc,
            )
            stale = self._load_cached(cache_key, cutoff, allow_stale=True)
            return stale or []

        self._store_cached(cache_key, chunks)
        return chunks

    def _parse_rss_xml(
        self,
        raw_xml: str | bytes,
        *,
        instrument: WatchlistInstrument,
        default_source_name: str,
        doc_type: DocType,
        ingested_via: str,
        cutoff: datetime,
        filter_by_relevance: bool,
        is_google_news: bool,
    ) -> list[EvidenceChunk]:
        stream: io.BytesIO | io.StringIO = (
            io.BytesIO(raw_xml) if isinstance(raw_xml, bytes) else io.StringIO(raw_xml)
        )
        parsed = feedparser.parse(stream)
        entries = getattr(parsed, "entries", None) or []
        if getattr(parsed, "bozo", False) and not entries:
            raise ValueError(f"Malformed RSS payload for {ingested_via}")
        stock_patterns, macro_patterns = _build_relevance_patterns(instrument)

        chunks: list[EvidenceChunk] = []
        for entry in entries:
            raw_title = strip_html(str(entry.get("title") or ""))
            if not raw_title:
                continue

            pub_dt = _parse_utc_datetime(
                entry.get("published_parsed")
                or entry.get("updated_parsed")
                or entry.get("published")
                or entry.get("updated")
            )
            if pub_dt is None or pub_dt > cutoff:
                continue

            entry_link = str(entry.get("link") or "").strip() or None
            source_obj = entry.get("source")
            source_name = ""
            source_href: str | None = None
            if isinstance(source_obj, dict):
                source_name = str(source_obj.get("title") or "").strip()
                source_href = str(source_obj.get("href") or "").strip() or None
            elif source_obj is not None:
                source_name = str(getattr(source_obj, "title", "") or "").strip()
                source_href = str(getattr(source_obj, "href", "") or "").strip() or None

            clean_title = raw_title
            if is_google_news and not source_name and " - " in raw_title:
                head, tail = raw_title.rsplit(" - ", 1)
                if head.strip() and tail.strip():
                    clean_title = head.strip()
                    source_name = tail.strip()
            elif is_google_news and source_name and raw_title.endswith(f" - {source_name}"):
                clean_title = raw_title[: -len(f" - {source_name}")].strip() or raw_title

            if not source_name:
                source_name = default_source_name

            clean_summary = strip_html(
                str(entry.get("summary") or entry.get("description") or "")
            )
            combined_text = f"{clean_title} {clean_summary}"
            if filter_by_relevance and not _is_relevant_to_instrument(
                combined_text,
                instrument,
                doc_type,
                stock_patterns,
                macro_patterns,
            ):
                continue

            tier_url = source_href or entry_link
            target_ticker = (
                "MACRO"
                if doc_type == "macro_release"
                and not any(p.search(combined_text) for p in stock_patterns)
                else instrument.ticker
            )
            chunks.append(
                _make_evidence_chunk(
                    ticker=target_ticker,
                    doc_type=doc_type,
                    title=clean_title,
                    source_name=source_name,
                    source_tier=classify_source_tier(source_name, tier_url),
                    url=entry_link or source_href,
                    published_at=pub_dt,
                    ingested_via=ingested_via,
                    passage_text=_build_passage_text(clean_title, clean_summary),
                )
            )
        return chunks

    def _fetch_google_news_rss(
        self,
        instrument: WatchlistInstrument,
        as_of: date,
        lookback_days: int,
        *,
        start_date: date | None = None,
    ) -> list[EvidenceChunk]:
        if instrument.ticker.upper() in {"MACRO", "NIFTY50"}:
            query = '("RBI" OR "Nifty 50" OR "Indian economy")'
            doc_type: DocType = "macro_release"
        else:
            clean_name = re.sub(
                r"\b(Ltd\.?|Limited)\b",
                "",
                instrument.company_name,
                flags=re.IGNORECASE,
            ).strip()
            query = (
                f'("{clean_name}" OR {instrument.ticker}) NSE'
                if clean_name and clean_name.upper() != instrument.ticker.upper()
                else f"{instrument.ticker} NSE"
            )
            doc_type = "news_article"

        effective_start = (
            min(start_date, as_of)
            if start_date is not None
            else (as_of - timedelta(days=max(1, lookback_days)))
        )
        sub_windows = split_date_range_monthly(effective_start, as_of)
        collected: list[EvidenceChunk] = []
        misses: list[tuple[date, date, str, str]] = []

        for w_start, w_end in sub_windows:
            feed_kind = f"google_news_rss:{w_start.isoformat()}:{w_end.isoformat()}"
            cache_key = self._cache_key(instrument.ticker, w_end, feed_kind)
            w_cutoff = end_of_day_utc(w_end)
            fresh = self._load_cached(cache_key, w_cutoff, allow_stale=False)
            if fresh is not None:
                collected.extend(fresh)
                continue
            if not self.settings.enable_live_network:
                stale = self._load_cached(cache_key, w_cutoff, allow_stale=True)
                if stale:
                    collected.extend(stale)
                continue
            url = build_google_news_rss_url(query, as_of=w_end, start_date=w_start)
            misses.append((w_start, w_end, cache_key, url))

        if misses:
            raw_results: dict[str, str | bytes | Exception] = {}
            if len(misses) == 1:
                _, _, _, url = misses[0]
                try:
                    raw_results[url] = self.rss_fetcher(url)
                except Exception as exc:  # pragma: no cover - defensive wrapper
                    raw_results[url] = exc
            else:
                def _grab(target_url: str) -> tuple[str, str | bytes | Exception]:
                    try:
                        return target_url, self.rss_fetcher(target_url)
                    except Exception as exc:
                        return target_url, exc

                with ThreadPoolExecutor(max_workers=min(6, len(misses))) as pool:
                    for target_url, payload in pool.map(lambda m: _grab(m[3]), misses):
                        raw_results[target_url] = payload

            for w_start, w_end, cache_key, url in misses:
                w_cutoff = end_of_day_utc(w_end)
                w_floor = datetime(w_start.year, w_start.month, w_start.day, tzinfo=UTC)
                payload = raw_results.get(url)
                if isinstance(payload, Exception) or payload is None:
                    logger.warning(
                        "News source google_news_rss window %s..%s failed for %s: %s",
                        w_start,
                        w_end,
                        instrument.ticker,
                        payload,
                    )
                    stale = self._load_cached(cache_key, w_cutoff, allow_stale=True)
                    if stale:
                        collected.extend(stale)
                    continue
                try:
                    parsed = self._parse_rss_xml(
                        payload,
                        instrument=instrument,
                        default_source_name="Google News",
                        doc_type=doc_type,
                        ingested_via="google_news_rss",
                        cutoff=w_cutoff,
                        filter_by_relevance=False,
                        is_google_news=True,
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed parsing google_news_rss window %s..%s for %s: %s",
                        w_start,
                        w_end,
                        instrument.ticker,
                        exc,
                    )
                    stale = self._load_cached(cache_key, w_cutoff, allow_stale=True)
                    if stale:
                        collected.extend(stale)
                    continue

                window_chunks = [c for c in parsed if w_floor <= c.published_at <= w_cutoff]
                self._store_cached(cache_key, window_chunks)
                collected.extend(window_chunks)

        return _deduplicate_chunks(collected)

    def _fetch_direct_rss(
        self,
        spec: RssFeedSpec,
        instrument: WatchlistInstrument,
        as_of: date,
    ) -> list[EvidenceChunk]:
        raw_xml = self.rss_fetcher(spec.url)
        return self._parse_rss_xml(
            raw_xml,
            instrument=instrument,
            default_source_name=spec.source_name,
            doc_type=spec.doc_type,
            ingested_via=spec.feed_kind,
            cutoff=end_of_day_utc(as_of),
            filter_by_relevance=True,
            is_google_news=False,
        )

    def _fetch_upstox_news(
        self,
        instrument: WatchlistInstrument,
        as_of: date,
    ) -> list[EvidenceChunk]:
        if not self.upstox_client.is_available() or not instrument.instrument_key.startswith(
            "NSE_EQ|"
        ):
            return []
        raw_items = self.upstox_client.get_instrument_news([instrument.instrument_key])
        cutoff = end_of_day_utc(as_of)

        chunks: list[EvidenceChunk] = []
        for item in raw_items:
            title = strip_html(str(item.get("heading") or item.get("title") or ""))
            if not title:
                continue
            pub_dt = _parse_utc_datetime(
                item.get("published_time")
                or item.get("published_at")
                or item.get("pubDate")
            )
            if pub_dt is None or pub_dt > cutoff:
                continue

            raw_link = item.get("article_link") or item.get("url") or item.get("link") or ""
            url = str(raw_link).strip() or None
            source_name = str(
                item.get("source")
                or item.get("source_name")
                or item.get("publisher")
                or _publisher_from_url(url)
                or "Upstox News"
            ).strip()
            summary = strip_html(str(item.get("summary") or item.get("description") or ""))
            chunks.append(
                _make_evidence_chunk(
                    ticker=instrument.ticker,
                    doc_type="news_article",
                    title=title,
                    source_name=source_name,
                    source_tier=classify_source_tier(source_name, url),
                    url=url,
                    published_at=pub_dt,
                    ingested_via="upstox_news",
                    passage_text=_build_passage_text(title, summary),
                )
            )
        return chunks

    def _fetch_upstox_corporate_actions(
        self,
        instrument: WatchlistInstrument,
        as_of: date,
    ) -> list[EvidenceChunk]:
        if not self.upstox_client.is_available() or instrument.isin in {"MACRO", "NIFTY50"}:
            return []
        actions = self.upstox_client.get_corporate_actions(instrument.isin)
        cutoff = end_of_day_utc(as_of)

        chunks: list[EvidenceChunk] = []
        for action in actions:
            action_name = strip_html(str(action.get("name") or "Corporate Action"))
            details_list = action.get("event_details") or []
            details_map: dict[str, str] = {}
            if isinstance(details_list, list):
                for detail in details_list:
                    if isinstance(detail, dict):
                        k = str(detail.get("name") or "").strip()
                        v = str(detail.get("value") or "").strip()
                    else:
                        k = str(getattr(detail, "name", "") or "").strip()
                        v = str(getattr(detail, "value", "") or "").strip()
                    if k and v:
                        details_map[k.lower()] = v

            raw_date = (
                details_map.get("announcement date")
                or details_map.get("announcement_date")
                or action.get("announcement_date")
                or action.get("published_at")
                or details_map.get("ex-date")
                or action.get("ex_date")
                or action.get("expiry_date")
            )
            pub_dt = _parse_utc_datetime(raw_date)
            if pub_dt is None or pub_dt > cutoff:
                continue

            amount = action.get("amount")
            ratio = action.get("ratio")
            parts = [
                f"Official corporate action announcement for {instrument.ticker} "
                f"({instrument.isin}): {action_name}"
            ]
            if amount not in (None, "", 0, 0.0):
                parts.append(f"amount INR {amount}")
            if ratio not in (None, ""):
                parts.append(f"ratio {ratio}")
            for detail_name in ("announcement date", "ex-date", "record date"):
                if detail_name in details_map:
                    parts.append(f"{detail_name.title()}: {details_map[detail_name]}")
            if not details_map and action.get("expiry_date"):
                parts.append(f"Ex-date: {action['expiry_date']}")

            title_suffix = f" (INR {amount})" if amount not in (None, "", 0, 0.0) else ""
            title = f"{instrument.ticker} Corporate Action: {action_name}{title_suffix}"
            raw_action_url = action.get("url") or action.get("link")
            action_url = (
                str(raw_action_url).strip()
                if raw_action_url
                else f"https://www.nseindia.com/get-quotes/equity?symbol={instrument.ticker}"
            )
            chunks.append(
                _make_evidence_chunk(
                    ticker=instrument.ticker,
                    doc_type="corporate_action",
                    title=title,
                    source_name="Upstox Corporate Action",
                    source_tier="tier_1_verified",
                    url=action_url,
                    published_at=pub_dt,
                    ingested_via="upstox_corporate_action",
                    passage_text="; ".join(parts) + ".",
                )
            )
        return chunks

    def _fetch_yfinance_news(
        self,
        instrument: WatchlistInstrument,
        as_of: date,
    ) -> list[EvidenceChunk]:
        raw_items = self.yfinance_news_fetcher(instrument.yfinance_symbol)
        cutoff = end_of_day_utc(as_of)

        chunks: list[EvidenceChunk] = []
        for raw in raw_items:
            if not isinstance(raw, dict):
                continue
            content = raw.get("content") if isinstance(raw.get("content"), dict) else raw
            title = strip_html(str(content.get("title") or ""))
            if not title:
                continue

            pub_dt = _parse_utc_datetime(
                content.get("pubDate")
                or content.get("displayTime")
                or content.get("providerPublishTime")
                or raw.get("providerPublishTime")
            )
            if pub_dt is None or pub_dt > cutoff:
                continue

            canonical_obj = content.get("canonicalUrl")
            click_obj = content.get("clickThroughUrl")
            url = (
                (canonical_obj.get("url") if isinstance(canonical_obj, dict) else None)
                or (click_obj.get("url") if isinstance(click_obj, dict) else None)
                or content.get("link")
                or raw.get("link")
            )
            url_str = str(url).strip() if url else None

            provider_obj = content.get("provider")
            provider_name = (
                provider_obj.get("displayName") if isinstance(provider_obj, dict) else None
            )
            source_name = str(
                provider_name
                or content.get("publisher")
                or raw.get("publisher")
                or _publisher_from_url(url_str)
                or "Yahoo Finance"
            ).strip()

            raw_summary = (
                content.get("summary") or content.get("description") or raw.get("summary") or ""
            )
            summary = strip_html(str(raw_summary))
            chunks.append(
                _make_evidence_chunk(
                    ticker=instrument.ticker,
                    doc_type="news_article",
                    title=title,
                    source_name=source_name,
                    source_tier=classify_source_tier(source_name, url_str),
                    url=url_str,
                    published_at=pub_dt,
                    ingested_via="yfinance_news",
                    passage_text=_build_passage_text(title, summary),
                )
            )
        return chunks

    def fetch_news(
        self,
        ticker_or_instrument: str | WatchlistInstrument,
        as_of: date,
        *,
        start_date: date | None = None,
        lookback_days: int = 30,
        min_primary_results: int = 3,
    ) -> list[EvidenceChunk]:
        """Fetch, deduplicate, tier, and strictly <= as_of filter multi-source news chunks."""
        instrument = self._resolve_instrument(ticker_or_instrument)
        cutoff = end_of_day_utc(as_of)

        collected: list[EvidenceChunk] = []
        collected.extend(
            self._fetch_google_news_rss(
                instrument,
                as_of,
                lookback_days,
                start_date=start_date,
            )
        )
        for spec in DIRECT_RSS_FEEDS:
            collected.extend(
                self._with_ttl_cache(
                    instrument,
                    as_of,
                    spec.feed_kind,
                    lambda s=spec: self._fetch_direct_rss(s, instrument, as_of),
                )
            )
        # Upstox /v2/news only retains roughly the latest 7 days of headlines;
        # avoid wasteful API calls for historical windows older than 7 days.
        if (date.today() - as_of).days <= 7:
            collected.extend(
                self._with_ttl_cache(
                    instrument,
                    as_of,
                    "upstox_news",
                    lambda: self._fetch_upstox_news(instrument, as_of),
                )
            )
        collected.extend(
            self._with_ttl_cache(
                instrument,
                as_of,
                "upstox_corporate_actions",
                lambda: self._fetch_upstox_corporate_actions(instrument, as_of),
            )
        )

        primary_deduped = _deduplicate_chunks(collected)
        if len(primary_deduped) < min_primary_results:
            yf_chunks = self._with_ttl_cache(
                instrument,
                as_of,
                "yfinance_news",
                lambda: self._fetch_yfinance_news(instrument, as_of),
            )
            primary_deduped = _deduplicate_chunks([*primary_deduped, *yf_chunks])

        bounded = [chunk for chunk in primary_deduped if chunk.published_at <= cutoff]
        bounded.sort(
            key=lambda c: (c.published_at, _TIER_RANK[c.source_tier], c.chunk_id),
            reverse=True,
        )
        return bounded
