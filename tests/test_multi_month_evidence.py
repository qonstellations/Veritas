"""Offline tests for multi-month RSS window sharding and time-stratified evidence budgets."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from veritas.config import Settings
from veritas.data.cache import TTLCache
from veritas.data.evidence import EvidenceStore, compute_evidence_budget
from veritas.data.news_sources import (
    NewsSourceFetcher,
    split_date_range_monthly,
)
from veritas.data.upstox_client import ReadOnlyUpstoxClient
from veritas.schemas.evidence import EvidenceChunk, ShockInput


def test_split_date_range_monthly_and_dynamic_budget() -> None:
    end = date(2026, 12, 10)
    assert split_date_range_monthly(end - timedelta(days=30), end) == [
        (date(2026, 11, 10), end)
    ]

    six_month = split_date_range_monthly(end - timedelta(days=180), end)
    assert len(six_month) >= 6
    assert six_month[0][0] == date(2026, 6, 13)
    assert six_month[-1][1] == end
    # Non-overlapping contiguous spans
    for i in range(1, len(six_month)):
        assert six_month[i][0] == six_month[i - 1][1] + timedelta(days=1)

    assert compute_evidence_budget(start_date=end - timedelta(days=30), as_of=end) == 25
    assert compute_evidence_budget(start_date=end - timedelta(days=90), as_of=end) == 40
    assert compute_evidence_budget(start_date=end - timedelta(days=180), as_of=end) == 60


def test_multi_month_rss_sharding_and_upstox_7d_guard(tmp_path: Path) -> None:
    fetched_urls: list[str] = []

    def fake_rss_fetcher(url: str) -> bytes:
        fetched_urls.append(url)
        if "news.google.com" in url:
            # Extract after:YYYY-MM-DD so each monthly sub-window emits an article in that month.
            marker = "after:"
            after_str = url.split(marker, 1)[1][:10]
            return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google News</title>
<item>
  <title>Reliance capacity expansion note {after_str} - Livemint</title>
  <link>https://news.google.com/rss/articles/REL_{after_str}</link>
  <pubDate>{after_str}T10:00:00Z</pubDate>
  <description>Quarterly capacity and margin update for Reliance Industries.</description>
  <source url="https://www.livemint.com">Livemint</source>
</item>
</channel></rss>""".encode()
        return b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Feed</title></channel></rss>"""

    upstox_calls: list[str] = []

    class TrackingNewsApi:
        def get_news(self, category: str, **kwargs) -> SimpleNamespace:
            upstox_calls.append(kwargs.get("instrument_keys", ""))
            return SimpleNamespace(data=[])

    fetcher = NewsSourceFetcher(
        settings=Settings(_env_file=None, cache_db_path=tmp_path / "news.sqlite"),
        cache=TTLCache(tmp_path / "news.sqlite"),
        upstox_client=ReadOnlyUpstoxClient(news_api=TrackingNewsApi()),
        rss_fetcher=fake_rss_fetcher,
        yfinance_news_fetcher=lambda _sym: [],
    )

    # 1) Historical date (> 7 days before today): skips Upstox /v2/news, shards RSS across 6 months.
    old_end = date.today() - timedelta(days=20)
    old_start = old_end - timedelta(days=180)
    old_chunks = fetcher.fetch_news("RELIANCE", as_of=old_end, start_date=old_start)
    assert len(upstox_calls) == 0
    google_calls = [u for u in fetched_urls if "news.google.com" in u]
    assert len(google_calls) >= 6
    months_seen = {(c.published_at.year, c.published_at.month) for c in old_chunks}
    assert len(months_seen) >= 6

    # 2) Recent date (within 7 days of today): calls Upstox /v2/news.
    recent_end = date.today()
    fetcher.fetch_news("RELIANCE", as_of=recent_end, start_date=recent_end - timedelta(days=30))
    assert len(upstox_calls) == 1


def test_time_stratified_budget_preserves_pinned_and_spans_six_months(tmp_path: Path) -> None:
    end = date(2026, 12, 10)
    start = date(2026, 6, 13)
    store = EvidenceStore(
        settings=Settings(
            _env_file=None,
            cache_db_path=tmp_path / "store.sqlite",
            enable_live_network=False,
        ),
        cache=TTLCache(tmp_path / "store.sqlite"),
    )

    # Create 90 news chunks (15 in each of 6 months: Jul..Dec) + 2 tier-1 corporate actions.
    synthetic_chunks: list[EvidenceChunk] = []
    for month in (7, 8, 9, 10, 11, 12):
        for day in range(1, 16):
            if month == 12 and day > 10:
                continue
            synthetic_chunks.append(
                EvidenceChunk(
                    chunk_id=f"rel_m{month}_d{day}",
                    doc_id=f"doc_m{month}_d{day}",
                    ticker="RELIANCE",
                    doc_type="news_article",
                    title=f"Reliance monthly headline m{month} d{day}",
                    source_name="Livemint",
                    source_tier="tier_2_media",
                    url=f"https://www.livemint.com/rel-{month}-{day}",
                    published_at=datetime(2026, month, day, 9, 0, tzinfo=UTC),
                    ingested_via="google_news_rss",
                    passage_text=f"Reliance operational update for month {month} day {day}.",
                )
            )
    synthetic_chunks.append(
        EvidenceChunk(
            chunk_id="rel_corp_div",
            doc_id="doc_corp_div",
            ticker="RELIANCE",
            doc_type="corporate_action",
            title="Reliance Annual Dividend Declaration",
            source_name="Upstox Corporate Actions",
            source_tier="tier_1_verified",
            url="https://www.nseindia.com/corp",
            published_at=datetime(2026, 8, 20, 9, 0, tzinfo=UTC),
            ingested_via="upstox_corporate_actions",
            passage_text="Board approved dividend of ₹10 per share.",
        )
    )

    bundle = store.load_evidence_bundle(
        "RELIANCE",
        as_of=end,
        start_date=start,
        shock=ShockInput(preset="rate_hike"),
        extra_chunks=synthetic_chunks,
    )

    assert bundle.total_fetched > 60
    assert len(bundle.chunks) == 60
    # Pinned tier-1 filings, corporate actions, and judge shocks must all survive
    assert any(c.doc_type == "quarterly_filing" for c in bundle.chunks)
    assert any(c.chunk_id == "rel_corp_div" for c in bundle.chunks)
    assert any(c.ingested_via.startswith("judge_shock:") for c in bundle.chunks)
    # Time-stratified selection must represent all 6 news months (Jul..Dec 2026)
    news_months = {
        c.published_at.month for c in bundle.chunks if c.doc_type == "news_article"
    }
    assert {7, 8, 9, 10, 11, 12}.issubset(news_months)
