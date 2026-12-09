"""Offline tests for multi-source news/RSS ingestion, source tiering, and seed packs."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from upstox_client.rest import ApiException

from veritas.config import Settings
from veritas.data.cache import TTLCache
from veritas.data.news_sources import (
    NewsSourceFetcher,
    build_google_news_rss_url,
    classify_source_tier,
    default_rss_fetcher,
    load_filing_chunks,
    load_historical_seed_chunks,
    strip_html,
)
from veritas.data.upstox_client import ReadOnlyUpstoxClient
from veritas.data.watchlist import list_watchlist
from veritas.schemas.evidence import EvidenceChunk

_REPO_ROOT = Path(__file__).resolve().parents[1]


class FakeClock:
    def __init__(self, initial: float = 1_796_000_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


# ---------------------------------------------------------------------------
# Provenance Allowlist & HTML Sanitization Tests
# ---------------------------------------------------------------------------


def test_classify_source_tier_strict_allowlist_and_anti_spoofing() -> None:
    """Verify Tier 1, Tier 2, Tier 3 rules and resistance to domain/name spoofing."""
    assert classify_source_tier("NSE", "https://www.nseindia.com/filings") == "tier_1_verified"
    assert (
        classify_source_tier("Exchange Filing", "https://nsearchives.nseindia.com/doc.pdf")
        == "tier_1_verified"
    )
    assert classify_source_tier("BSE India", "https://www.bseindia.com/ann") == "tier_1_verified"
    assert classify_source_tier("RBI", "https://www.rbi.org.in/press") == "tier_1_verified"
    assert classify_source_tier("SEBI", "https://www.sebi.gov.in/circular") == "tier_1_verified"
    assert classify_source_tier("upstox_corporate_action", None) == "tier_1_verified"
    assert classify_source_tier("Reserve Bank of India (RBI)", None) == "tier_1_verified"

    assert (
        classify_source_tier(
            "Economic Times",
            "https://economictimes.indiatimes.com/markets/stocks/news/tcs",
        )
        == "tier_2_media"
    )
    assert (
        classify_source_tier("Livemint", "https://www.livemint.com/market/story")
        == "tier_2_media"
    )
    assert (
        classify_source_tier("Business Standard", "https://www.business-standard.com/article")
        == "tier_2_media"
    )
    assert (
        classify_source_tier("Moneycontrol", "https://www.moneycontrol.com/news/tcs")
        == "tier_2_media"
    )
    assert classify_source_tier("Reuters", "https://www.reuters.com/world/india") == "tier_2_media"
    assert classify_source_tier("CNBC-TV18", "https://www.cnbctv18.com/market") == "tier_2_media"
    assert (
        classify_source_tier("Financial Express", "https://www.financialexpress.com/market")
        == "tier_2_media"
    )
    assert (
        classify_source_tier(
            "Hindu BusinessLine",
            "https://www.thehindubusinessline.com/markets/story",
        )
        == "tier_2_media"
    )
    assert (
        classify_source_tier("Yahoo Finance", "https://finance.yahoo.com/news/tcs")
        == "tier_2_media"
    )
    assert classify_source_tier("PTI", None) == "tier_2_media"
    assert classify_source_tier("NDTV Profit", None) == "tier_2_media"
    assert classify_source_tier("BloombergQuint", None) == "tier_2_media"

    # Aggregator URLs defer to publisher name instead of auto-trusting google.com
    assert (
        classify_source_tier(
            "Livemint",
            "https://news.google.com/rss/articles/CBMi12345?oc=5",
        )
        == "tier_2_media"
    )
    assert (
        classify_source_tier(
            "Random Market Rumour Blog",
            "https://news.google.com/rss/articles/CBMi12345?oc=5",
        )
        == "tier_3_unverified"
    )

    # Anti-spoofing and Tier 3 rejections
    assert (
        classify_source_tier("NSE", "https://nseindia.com.evil-attacker.com/fake")
        == "tier_3_unverified"
    )
    assert classify_source_tier("RBI", "https://evil-rbi.org.in/press") == "tier_3_unverified"
    assert (
        classify_source_tier("Economic Times", "https://random-stock-tips.xyz/post")
        == "tier_3_unverified"
    )
    assert classify_source_tier("Yahoo", "https://news.yahoo.com/lifestyle") == "tier_3_unverified"
    assert (
        classify_source_tier("Economic Times", "https://t.me/stock_tips_channel")
        == "tier_3_unverified"
    )
    assert classify_source_tier("Economic Times Telegram", None) == "tier_3_unverified"
    assert classify_source_tier("Reddit r/IndianStreetBets", "https://www.reddit.com/r/isb") == (
        "tier_3_unverified"
    )
    assert classify_source_tier("WhatsApp Forward", None) == "tier_3_unverified"
    assert classify_source_tier("Anonymous Insider Tip", None) == "tier_3_unverified"
    assert classify_source_tier("NSE", "javascript:alert(1)") == "tier_3_unverified"


def test_strip_html_cleans_rss_summaries_and_entities() -> None:
    """HTML tags, script/style payloads, and encoded entities are stripped cleanly."""
    raw = (
        '<script>alert("xss")</script>'
        '<a href="https://www.livemint.com/tcs">TCS Q2 revenue&nbsp;grows 7.6%</a>'
        '&nbsp;<font color="#6f6f6f">Livemint</font>'
        "<p>Net margin &amp; cash flow held at &#8377;12,000 Cr.</p>"
        "&lt;b&gt;Verified&lt;/b&gt; summary<br/>Next line"
    )
    cleaned = strip_html(raw)
    assert "<" not in cleaned and ">" not in cleaned
    assert "alert" not in cleaned
    assert "TCS Q2 revenue grows 7.6%" in cleaned
    assert "Net margin & cash flow held at ₹12,000 Cr." in cleaned
    assert "Verified summary Next line" in cleaned


def test_build_google_news_rss_url_date_bounded_to_as_of() -> None:
    """Google News India RSS URL includes en-IN locale and after:/before: date filters."""
    url = build_google_news_rss_url(
        '("Tata Consultancy Services" OR TCS) NSE',
        as_of=date(2026, 12, 8),
        lookback_days=30,
    )
    assert url.startswith("https://news.google.com/rss/search?")
    assert "hl=en-IN" in url
    assert "gl=IN" in url
    assert "ceid=IN:en" in url or "ceid=IN%3Aen" in url
    assert "after:2026-11-08" in url
    assert "before:2026-12-09" in url


def test_default_rss_fetcher_rejects_non_allowlisted_article_urls() -> None:
    """Direct RSS fetcher refuses external article URLs outside RSS allowlist."""
    with pytest.raises(ValueError, match="non-allowlisted"):
        default_rss_fetcher("https://www.moneycontrol.com/news/business/some-article.html")


# ---------------------------------------------------------------------------
# Multi-Source Fetcher Tests (100% Offline XML + Mocked Upstox / yfinance)
# ---------------------------------------------------------------------------


def test_fetcher_combines_sources_never_scrapes_article_urls_and_enforces_as_of(
    tmp_path: Path,
) -> None:
    """Combines Google RSS, direct RSS, Upstox news, and corp actions without scraping URLs."""
    as_of = date(2026, 12, 8)
    fetched_urls: list[str] = []

    google_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google News</title>
<item>
  <title>TCS expands European cloud deal book - Livemint</title>
  <link>https://news.google.com/rss/articles/CBMiTCS01</link>
  <pubDate>Thu, 03 Dec 2026 09:30:00 GMT</pubDate>
  <description>&lt;a href="https://news.google.com/rss/articles/CBMiTCS01"&gt;
    TCS expands European cloud deal book&lt;/a&gt;&amp;nbsp;
    &lt;font&gt;Livemint&lt;/font&gt;</description>
  <source url="https://www.livemint.com">Livemint</source>
</item>
<item>
  <title>Anonymous tip claims TCS mega merger tomorrow - PennyBlog</title>
  <link>https://news.google.com/rss/articles/CBMiTCS02</link>
  <pubDate>Fri, 04 Dec 2026 11:00:00 GMT</pubDate>
  <description>&lt;p&gt;Unverified blog post about TCS.&lt;/p&gt;</description>
  <source url="https://pennyblog.example.in">PennyBlog</source>
</item>
<item>
  <title>Future TCS article after as_of must be dropped - Reuters</title>
  <link>https://news.google.com/rss/articles/CBMiTCS99</link>
  <pubDate>Wed, 09 Dec 2026 00:05:00 GMT</pubDate>
  <description>&lt;p&gt;Future leak content.&lt;/p&gt;</description>
  <source url="https://www.reuters.com">Reuters</source>
</item>
</channel></rss>"""

    et_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>ET Markets</title>
<item>
  <title>Tata Consultancy Services wins UK pension platform mandate</title>
  <link>https://economictimes.indiatimes.com/tech/tcs-uk-pension-deal?utm_source=rss</link>
  <pubDate>Tue, 01 Dec 2026 06:00:00 GMT</pubDate>
  <description>&lt;p&gt;TCS secured a multi-year platform contract.&lt;/p&gt;</description>
</item>
<item>
  <title>Unrelated Nifty Auto stock results highlight EV ramp</title>
  <link>https://economictimes.indiatimes.com/markets/auto-ev-results</link>
  <pubDate>Tue, 01 Dec 2026 07:00:00 GMT</pubDate>
  <description>&lt;p&gt;Auto companies expanded EV capacity.&lt;/p&gt;</description>
</item>
</channel></rss>"""

    livemint_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Livemint Markets</title>
<item>
  <title>IT sector results preview: TCS margin resilience watched</title>
  <link>https://www.livemint.com/market/it-sector-tcs-margins</link>
  <pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate>
  <description>&lt;p&gt;Analysts focus on TCS operating margin stability.&lt;/p&gt;</description>
</item>
</channel></rss>"""

    rbi_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>RBI Press Releases</title>
<item>
  <title>RBI Monetary Policy Statement keeps repo rate unchanged</title>
  <link>https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=9901</link>
  <pubDate>Fri, 04 Dec 2026 05:30:00 GMT</pubDate>
  <description>RBI held policy rates steady supporting domestic liquidity.</description>
</item>
</channel></rss>"""

    def fake_rss_fetcher(url: str) -> bytes:
        fetched_urls.append(url)
        if "news.google.com" in url:
            return google_xml
        if "economictimes.indiatimes.com" in url:
            return et_xml
        if "livemint.com" in url:
            return livemint_xml
        if "rbi.org.in" in url:
            return rbi_xml
        raise AssertionError(f"Unexpected URL fetched: {url}")

    class FakeNewsApi:
        def get_news(self, category: str, **kwargs) -> SimpleNamespace:
            assert category == "instrument_keys"
            assert kwargs["instrument_keys"] == "NSE_EQ|INE467B01029"
            return SimpleNamespace(
                data=[
                    SimpleNamespace(
                        heading="TCS launches Sovereign Cloud practice in India",
                        summary="<b>TCS</b> unveiled enterprise cloud compliance services.",
                        article_link="https://www.moneycontrol.com/news/business/tcs-cloud-2026.html",
                        published_time="2026-12-02T08:00:00Z",
                    ),
                    SimpleNamespace(
                        heading="Future Upstox news leak",
                        summary="Must be dropped by as_of guard.",
                        article_link="https://www.moneycontrol.com/news/future-leak.html",
                        published_time="2026-12-10T08:00:00Z",
                    ),
                ]
            )

    class FakeCorpFundamentalsApi:
        def get_corporate_actions(self, isin: str) -> SimpleNamespace:
            assert isin == "INE467B01029"
            return SimpleNamespace(
                data=[
                    {
                        "name": "Interim Dividend",
                        "amount": 11.0,
                        "expiry_date": "2026-11-20",
                        "event_details": [
                            {"name": "Announcement date", "value": "2026-11-05"},
                            {"name": "Ex-date", "value": "2026-11-20"},
                        ],
                    },
                    {
                        "name": "Special Dividend",
                        "amount": 50.0,
                        "event_details": [
                            {"name": "Announcement date", "value": "2026-12-11"},
                        ],
                    },
                ]
            )

    def fail_yf(symbol: str) -> list[dict[str, object]]:  # pragma: no cover
        raise AssertionError("yfinance fallback should not run when primary sources >= 3")

    fetcher = NewsSourceFetcher(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "news.sqlite"),
        cache=TTLCache(tmp_path / "news.sqlite"),
        upstox_client=ReadOnlyUpstoxClient(
            news_api=FakeNewsApi(),
            fundamentals_api=FakeCorpFundamentalsApi(),
        ),
        rss_fetcher=fake_rss_fetcher,
        yfinance_news_fetcher=fail_yf,
    )

    chunks = fetcher.fetch_news("TCS", as_of=as_of)

    assert len(fetched_urls) == 4
    assert all(
        url.startswith("https://news.google.com/rss/search") or "rss" in url
        for url in fetched_urls
    )
    assert not any("tcs-uk-pension-deal" in url for url in fetched_urls)
    assert not any("CBMiTCS" in url for url in fetched_urls)

    cutoff = datetime(2026, 12, 8, 23, 59, 59, 999999, tzinfo=UTC)
    assert all(chunk.published_at <= cutoff for chunk in chunks)
    titles = [c.title for c in chunks]
    assert not any("Future" in t or "Special Dividend" in t for t in titles)
    assert not any("Auto stock" in t for t in titles)

    corp = [c for c in chunks if c.doc_type == "corporate_action"]
    assert len(corp) == 1
    assert corp[0].source_tier == "tier_1_verified"
    assert corp[0].published_at == datetime(2026, 11, 5, 0, 0, tzinfo=UTC)
    assert "11.0" in corp[0].passage_text or "11" in corp[0].passage_text

    penny = next(c for c in chunks if "PennyBlog" in c.source_name)
    assert penny.source_tier == "tier_3_unverified"

    mc = next(c for c in chunks if "Sovereign Cloud" in c.title)
    assert mc.source_tier == "tier_2_media"
    assert "<b>" not in mc.passage_text

    rbi = next(c for c in chunks if c.doc_type == "macro_release")
    assert rbi.source_tier == "tier_1_verified"


def test_short_ticker_lt_does_not_false_match_substrings_in_direct_rss(tmp_path: Path) -> None:
    """Word-boundary matching prevents 'LT' from matching words like 'results' or 'volatility'."""
    as_of = date(2026, 12, 8)
    et_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>ET Markets</title>
<item>
  <title>Quarterly results show market volatility across banks</title>
  <link>https://economictimes.indiatimes.com/markets/banks-volatility</link>
  <pubDate>Thu, 03 Dec 2026 09:00:00 GMT</pubDate>
  <description>Multiple lenders reported higher volatility.</description>
</item>
<item>
  <title>Larsen &amp; Toubro secures metro rail corridor order</title>
  <link>https://economictimes.indiatimes.com/industry/lt-metro-order</link>
  <pubDate>Thu, 03 Dec 2026 10:00:00 GMT</pubDate>
  <description>L&amp;T bagged an infrastructure EPC mandate.</description>
</item>
</channel></rss>"""

    def rss_only_et(url: str) -> bytes:
        if "economictimes.indiatimes.com" in url:
            return et_xml
        return b"<rss version='2.0'><channel></channel></rss>"

    fetcher = NewsSourceFetcher(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "lt.sqlite"),
        cache=TTLCache(tmp_path / "lt.sqlite"),
        upstox_client=ReadOnlyUpstoxClient(access_token=None),
        rss_fetcher=rss_only_et,
        yfinance_news_fetcher=lambda _sym: [],
    )

    chunks = fetcher.fetch_news("LT", as_of=as_of)
    assert len(chunks) == 1
    assert "Larsen & Toubro" in chunks[0].title


def test_deduplication_prefers_higher_tier_and_strips_tracking_params(tmp_path: Path) -> None:
    """Deduplicates same normalized URL (ignoring utm_*) and same normalized title+date."""
    as_of = date(2026, 12, 8)
    google_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google News</title>
<item>
  <title>INFY announces buyback record date</title>
  <link>https://www.moneycontrol.com/news/infy-buyback?utm_source=google&amp;utm_medium=rss</link>
  <pubDate>Tue, 01 Dec 2026 08:00:00 GMT</pubDate>
  <description>Infosys sets record date for share buyback.</description>
  <source url="https://www.moneycontrol.com">Moneycontrol</source>
</item>
<item>
  <title>Infosys announces Q2 dividend payout</title>
  <link>https://www.livemint.com/companies/infy-dividend</link>
  <pubDate>Mon, 30 Nov 2026 09:00:00 GMT</pubDate>
  <description>Short media note.</description>
  <source url="https://www.livemint.com">Livemint</source>
</item>
</channel></rss>"""

    et_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>ET</title>
<item>
  <title>INFY announces buyback record date</title>
  <link>https://www.moneycontrol.com/news/infy-buyback?utm_campaign=et</link>
  <pubDate>Tue, 01 Dec 2026 08:00:00 GMT</pubDate>
  <description>Infosys sets record date for share buyback via Moneycontrol feed.</description>
</item>
</channel></rss>"""

    class FakeUpstoxNewsApi:
        def get_news(self, category: str, **kwargs) -> SimpleNamespace:
            return SimpleNamespace(
                data=[
                    SimpleNamespace(
                        heading="Infosys announces Q2 dividend payout",
                        summary="Official NSE corporate disclosure on Infosys dividend payout.",
                        article_link="https://www.nseindia.com/corporate/infy-dividend",
                        published_time="2026-11-30T10:00:00Z",
                    )
                ]
            )

    def rss_fn(url: str) -> bytes:
        if "news.google.com" in url:
            return google_xml
        if "economictimes.indiatimes.com" in url:
            return et_xml
        return b"<rss version='2.0'><channel></channel></rss>"

    fetcher = NewsSourceFetcher(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "dedup.sqlite"),
        cache=TTLCache(tmp_path / "dedup.sqlite"),
        upstox_client=ReadOnlyUpstoxClient(news_api=FakeUpstoxNewsApi()),
        rss_fetcher=rss_fn,
        yfinance_news_fetcher=lambda _sym: [],
    )

    chunks = fetcher.fetch_news("INFY", as_of=as_of)
    buyback = [c for c in chunks if "buyback" in c.title.lower()]
    dividend = [c for c in chunks if "dividend" in c.title.lower()]
    assert len(buyback) == 1
    assert len(dividend) == 1
    assert dividend[0].source_tier == "tier_1_verified"


def test_ttl_cache_1800s_keyed_by_ticker_as_of_and_feed_kind_and_stale_fallback(
    tmp_path: Path,
) -> None:
    """SQLite cache serves hits within 1800s, expires after 1800s, and falls back to stale."""
    as_of = date(2026, 12, 8)
    clock = FakeClock()
    db_path = tmp_path / "ttl.sqlite"
    cache = TTLCache(db_path, clock_fn=clock)
    calls = 0
    should_fail_live = False

    google_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google News</title>
<item>
  <title>HDFCBANK retail deposits rise steadily - Livemint</title>
  <link>https://www.livemint.com/hdfcbank-deposits-2026</link>
  <pubDate>Thu, 03 Dec 2026 10:00:00 GMT</pubDate>
  <description>HDFC Bank reported healthy CASA deposit inflows.</description>
  <source url="https://www.livemint.com">Livemint</source>
</item>
</channel></rss>"""

    def counting_rss(url: str) -> bytes:
        nonlocal calls
        calls += 1
        if should_fail_live:
            return b"not-valid-xml"
        if "news.google.com" in url:
            return google_xml
        return b"<rss version='2.0'><channel></channel></rss>"

    fetcher = NewsSourceFetcher(
        settings=Settings(_env_file=None, cache_db_path=db_path, rss_ttl_seconds=1800),
        cache=cache,
        upstox_client=ReadOnlyUpstoxClient(access_token=None),
        rss_fetcher=counting_rss,
        yfinance_news_fetcher=lambda _sym: [],
    )

    first = fetcher.fetch_news("HDFCBANK", as_of=as_of)
    assert len(first) == 1
    initial_calls = calls
    assert initial_calls >= 4

    with sqlite3.connect(db_path) as conn:
        keys = [row[0] for row in conn.execute("SELECT cache_key FROM ttl_cache").fetchall()]
    assert any("HDFCBANK" in k and "2026-12-08" in k and "google_news_rss" in k for k in keys)

    # Within 1800s TTL -> zero additional RSS/yfinance calls & deterministic chunk_ids
    clock.advance(1799)
    second = fetcher.fetch_news("HDFCBANK", as_of=as_of)
    assert second == first
    assert calls == initial_calls

    # After 1800s expiry with malformed XML response -> falls back to stale cache without
    # poisoning the cache with empty results
    clock.advance(2)
    should_fail_live = True
    third = fetcher.fetch_news("HDFCBANK", as_of=as_of)
    assert third == first
    assert calls > initial_calls

    # Once live recovers, fresh fetch succeeds normally
    should_fail_live = False
    fourth = fetcher.fetch_news("HDFCBANK", as_of=as_of)
    assert fourth == first


def test_resilience_when_feeds_fail_and_yfinance_fallback_on_sparse_results(tmp_path: Path) -> None:
    """Partial feed exceptions never propagate, and yfinance fills sparse/failed primary feeds."""
    as_of = date(2026, 12, 8)
    yf_calls: list[str] = []

    class Failing401NewsApi:
        def get_news(self, *args, **kwargs):
            exc = ApiException(status=401, reason="Unauthorized")
            exc.body = '{"errors":[{"errorCode":"UDAPI100050"}]}'
            raise exc

    def failing_rss(url: str) -> bytes:
        if "news.google.com" in url:
            raise TimeoutError("Google News RSS timed out")
        if "economictimes.indiatimes.com" in url:
            raise OSError("ET unreachable")
        if "livemint.com" in url:
            return b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<item>
  <title>Reliance Retail festive volume rises</title>
  <link>https://www.livemint.com/companies/reliance-retail-festive</link>
  <pubDate>Tue, 01 Dec 2026 09:00:00 GMT</pubDate>
  <description>Reliance Retail saw healthy festive demand.</description>
</item>
</channel></rss>"""
        return b"not-valid-xml"

    def fake_yf_news(symbol: str) -> list[dict[str, object]]:
        yf_calls.append(symbol)
        return [
            {
                "id": "yf-1",
                "content": {
                    "title": "Reliance expands Jamnagar solar giga-complex",
                    "summary": "New energy capex milestones reached ahead of schedule.",
                    "pubDate": "2026-12-04T07:30:00Z",
                    "provider": {"displayName": "Reuters"},
                    "canonicalUrl": {"url": "https://www.reuters.com/energy/reliance-solar-2026"},
                },
            },
            {
                "uuid": "yf-2",
                "title": "Reliance Jio 5G subscriber growth continues",
                "publisher": "Yahoo Finance",
                "link": "https://finance.yahoo.com/news/reliance-jio-5g-2026.html",
                "providerPublishTime": 1796200000,  # 2026-12-02 UTC
                "summary": "Reliance Jio posted steady ARPU expansion.",
            },
            {
                "id": "yf-future",
                "content": {
                    "title": "Future Reliance post-as_of item",
                    "summary": "Should be filtered out.",
                    "pubDate": "2026-12-10T07:30:00Z",
                    "provider": {"displayName": "Reuters"},
                    "canonicalUrl": {"url": "https://www.reuters.com/future-reliance"},
                },
            },
        ]

    fetcher = NewsSourceFetcher(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "resilient.sqlite"),
        cache=TTLCache(tmp_path / "resilient.sqlite"),
        upstox_client=ReadOnlyUpstoxClient(news_api=Failing401NewsApi()),
        rss_fetcher=failing_rss,
        yfinance_news_fetcher=fake_yf_news,
    )

    chunks = fetcher.fetch_news("RELIANCE", as_of=as_of)
    assert yf_calls == ["RELIANCE.NS"]
    titles = [c.title for c in chunks]
    assert "Reliance Retail festive volume rises" in titles
    assert "Reliance expands Jamnagar solar giga-complex" in titles
    assert "Reliance Jio 5G subscriber growth continues" in titles
    assert "Future Reliance post-as_of item" not in titles
    assert all(c.source_tier == "tier_2_media" for c in chunks)


def test_enable_live_network_false_skips_live_sources(tmp_path: Path) -> None:
    """When enable_live_network=False, no RSS, Upstox, or yfinance calls occur."""

    def fail_if_called(*args, **kwargs):  # pragma: no cover
        raise AssertionError("Live fetcher must not run when enable_live_network=False")

    with patch("veritas.data.news_sources.default_rss_fetcher", side_effect=fail_if_called):
        fetcher = NewsSourceFetcher(
            settings=Settings(
                _env_file=None,
                cache_db_path=tmp_path / "offline.sqlite",
                enable_live_network=False,
            ),
            cache=TTLCache(tmp_path / "offline.sqlite"),
            upstox_client=ReadOnlyUpstoxClient(access_token=None),
            rss_fetcher=fail_if_called,
            yfinance_news_fetcher=fail_if_called,
        )
        assert fetcher.fetch_news("TCS", as_of=date(2026, 12, 8)) == []


# ---------------------------------------------------------------------------
# Curated Filings & Dated Historical Seed Pack Validation
# ---------------------------------------------------------------------------


def test_watchlist_filings_json_covers_all_10_tickers_and_macro_with_tier1_provenance() -> None:
    """All 10 watchlist tickers have 2 distinct tier_1_verified filing chunks <= 2026-12-08."""
    filings_path = _REPO_ROOT / "data" / "filings" / "watchlist_filings.json"
    raw_items = json.loads(filings_path.read_text(encoding="utf-8"))
    assert isinstance(raw_items, list)
    assert len(raw_items) >= 21

    chunks = [EvidenceChunk.model_validate(item) for item in raw_items]
    assert len({c.chunk_id for c in chunks}) == len(chunks)

    cutoff = datetime(2026, 12, 8, 23, 59, 59, 999999, tzinfo=UTC)
    for chunk in chunks:
        assert chunk.source_tier == "tier_1_verified"
        assert classify_source_tier(chunk.source_name, chunk.url) == "tier_1_verified"
        assert chunk.published_at <= cutoff
        assert chunk.security_flags == []

    watchlist_tickers = [inst.ticker for inst in list_watchlist()]
    assert len(watchlist_tickers) == 10
    for ticker in watchlist_tickers:
        ticker_chunks = [c for c in chunks if c.ticker == ticker]
        assert len(ticker_chunks) == 2
        assert all(c.doc_type == "quarterly_filing" for c in ticker_chunks)
        assert len({c.passage_text for c in ticker_chunks}) == 2
        assert all(
            datetime(2026, 10, 1, tzinfo=UTC) <= c.published_at <= cutoff
            for c in ticker_chunks
        )

    macro_chunks = [c for c in chunks if c.ticker in {"MACRO", "NIFTY50"}]
    assert 1 <= len(macro_chunks) <= 2

    oct_cutoff = datetime(2026, 10, 15, 23, 59, 59, 999999, tzinfo=UTC)
    loaded_tcs = load_filing_chunks("TCS", as_of=date(2026, 10, 15))
    assert any(c.ticker == "TCS" for c in loaded_tcs)
    assert all(c.published_at <= oct_cutoff for c in loaded_tcs)
    assert load_filing_chunks("TCS", as_of=date(2026, 9, 30)) == []


def test_historical_seed_news_json_spans_july_to_december_and_filters_by_as_of() -> None:
    """Seed news validates cleanly, covers 2026-07-15..2026-12-05, and filters <= as_of."""
    seed_path = _REPO_ROOT / "data" / "historical_news" / "seed_news.json"
    raw_items = json.loads(seed_path.read_text(encoding="utf-8"))
    assert isinstance(raw_items, list)
    assert 20 <= len(raw_items) <= 30

    chunks = [EvidenceChunk.model_validate(item) for item in raw_items]
    assert len({c.chunk_id for c in chunks}) == len(chunks)

    min_dt = datetime(2026, 7, 15, 0, 0, tzinfo=UTC)
    max_dt = datetime(2026, 12, 5, 23, 59, 59, 999999, tzinfo=UTC)
    for chunk in chunks:
        assert min_dt <= chunk.published_at <= max_dt
        assert chunk.source_tier in {"tier_1_verified", "tier_2_media"}
        assert classify_source_tier(chunk.source_name, chunk.url) == chunk.source_tier

    present_tickers = {c.ticker for c in chunks}
    for inst in list_watchlist():
        assert inst.ticker in present_tickers
    assert "MACRO" in present_tickers or "NIFTY50" in present_tickers

    sep_as_of = date(2026, 9, 15)
    sep_cutoff = datetime(2026, 9, 15, 23, 59, 59, 999999, tzinfo=UTC)
    sep_chunks = load_historical_seed_chunks("HDFCBANK", as_of=sep_as_of)
    assert any(c.ticker == "HDFCBANK" for c in sep_chunks)
    assert all(c.published_at <= sep_cutoff for c in sep_chunks)
