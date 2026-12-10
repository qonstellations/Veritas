"""Offline tests for multi-month RSS window sharding and time-stratified evidence budgets."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from veritas.agents.debate import DebateOrchestrator
from veritas.agents.llm import LLMResponse
from veritas.config import Settings
from veritas.data.cache import TTLCache
from veritas.data.evidence import EvidenceStore, compute_evidence_budget, select_key_evidence_chunks
from veritas.data.news_sources import (
    NewsSourceFetcher,
    split_date_range_monthly,
)
from veritas.data.upstox_client import ReadOnlyUpstoxClient
from veritas.schemas.debate import (
    AgentClaim,
    CatalystBrief,
    ChairThesis,
    EvidenceTriageBrief,
    ForensicBrief,
    RedTeamAudit,
    RedTeamRuling,
    TriagedDevelopment,
)
from veritas.schemas.evidence import EvidenceChunk, ShockInput
from veritas.schemas.market import Fundamentals, PriceMetrics, QuantSnapshot
from veritas.security.sanitizer import format_untrusted_evidence_block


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


def test_select_key_evidence_chunks_dedupes_topics_and_strips_dup_title() -> None:
    pub = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    filing = EvidenceChunk(
        chunk_id="REL_Q2",
        doc_id="doc_q2",
        ticker="RELIANCE",
        doc_type="quarterly_filing",
        title="Reliance Q2 FY27 Results",
        source_name="BSE Filing",
        source_tier="tier_1_verified",
        url="https://www.bseindia.com/q2",
        published_at=pub,
        ingested_via="filings_seed",
        passage_text="Revenue rose 9.8% YoY with Jio ARPU improving to ₹211.",
    )
    dup1 = EvidenceChunk(
        chunk_id="dup1",
        doc_id="d_dup1",
        ticker="RELIANCE",
        doc_type="news_article",
        title="Reliance Jio expands 5G broadband footprint across metro cities",
        source_name="Livemint",
        source_tier="tier_2_media",
        url="https://livemint.com/1",
        published_at=pub,
        ingested_via="google_news_rss",
        passage_text=(
            "Reliance Jio expands 5G broadband footprint across metro cities. "
            "Full rollout report with tariff context."
        ),
    )
    dup2 = EvidenceChunk(
        chunk_id="dup2",
        doc_id="d_dup2",
        ticker="RELIANCE",
        doc_type="news_article",
        title="Reliance Jio expands 5G broadband footprint across Indian metro cities",
        source_name="Random Blog",
        source_tier="tier_3_unverified",
        url="https://blog.example/1",
        published_at=pub,
        ingested_via="google_news_rss",
        passage_text="Reliance Jio expands 5G broadband footprint across Indian metro cities",
    )
    distinct = EvidenceChunk(
        chunk_id="dist1",
        doc_id="d_dist1",
        ticker="RELIANCE",
        doc_type="news_article",
        title="Reliance Retail EBITDA margins hold steady on festival demand",
        source_name="Economic Times",
        source_tier="tier_2_media",
        url="https://economictimes.indiatimes.com/1",
        published_at=pub - timedelta(days=30),
        ingested_via="google_news_rss",
        passage_text="Festival store footfalls drove retail margin stability.",
    )

    focused = select_key_evidence_chunks([filing, dup1, dup2, distinct], ticker="RELIANCE", limit=3)
    ids = {c.chunk_id for c in focused}
    assert "REL_Q2" in ids
    assert "dup1" in ids
    assert "dist1" in ids
    assert "dup2" not in ids

    xml_block = format_untrusted_evidence_block([dup1])
    # Title still in attribute, body avoids verbatim leading duplicate prefix
    assert 'title="Reliance Jio expands 5G broadband footprint across metro cities"' in xml_block
    assert ">Full rollout report with tariff context.</evidence>" in xml_block


def test_debate_orchestrator_passes_catalyst_to_forensic_and_shrinks_chair_context() -> None:
    pub = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    chunks = [
        EvidenceChunk(
            chunk_id="REL_Q2",
            doc_id="doc_q2",
            ticker="RELIANCE",
            doc_type="quarterly_filing",
            title="Reliance Q2 FY27 Results",
            source_name="BSE Filing",
            source_tier="tier_1_verified",
            url="https://www.bseindia.com/q2",
            published_at=pub,
            ingested_via="filings_seed",
            passage_text="Consolidated EBITDA improved while net debt remained stable.",
        ),
        *[
            EvidenceChunk(
                chunk_id=f"NEWS_{i}",
                doc_id=f"doc_n_{i}",
                ticker="RELIANCE",
                doc_type="news_article",
                title=f"Distinct market update #{i} about O2C refining cycle",
                source_name="Livemint",
                source_tier="tier_2_media",
                url=f"https://www.livemint.com/{i}",
                published_at=pub - timedelta(days=i),
                ingested_via="google_news_rss",
                passage_text=f"Unique snippet number {i} tracking refining margins.",
            )
            for i in range(1, 45)
        ],
    ]
    quant = QuantSnapshot(
        ticker="RELIANCE",
        instrument_key="NSE_EQ|INE002A01018",
        sector="Oil & Gas",
        as_of=date(2026, 12, 8),
        source="cache",
        price_metrics=PriceMetrics(last_close=1324.0, return_1m_pct=2.1, vs_nifty50_3m_pct=1.4),
        fundamentals=Fundamentals(pe_ratio=18.8),
    )

    captured_prompts: dict[str, str] = {}

    class CapturingLLM:
        def complete_json(self, *, role, system_prompt, user_prompt, response_model, **_kwargs):
            captured_prompts[role] = user_prompt
            resp = LLMResponse(
                content="{}",
                model="test-model",
                prompt_tokens=100,
                completion_tokens=50,
                latency_ms=10,
                estimated_cost_usd=0.0,
            )
            if role == "triage":
                return (
                    EvidenceTriageBrief(
                        developments=[
                            TriagedDevelopment(
                                chunk_id=f"NEWS_{idx}",
                                event_date="08/12/2026",
                                summary=f"Refining cycle update #{idx}",
                                direction="MIXED",
                            )
                            for idx in range(1, 9)
                        ]
                    ),
                    resp,
                )
            if role == "catalyst":
                return (
                    CatalystBrief(
                        summary="Jio & O2C resilience.",
                        claims=[
                            AgentClaim(
                                claim_id="cat_1",
                                agent_role="catalyst",
                                statement="Stable EBITDA supported upside.",
                                cited_chunk_ids=["REL_Q2", "NEWS_1"],
                            )
                        ],
                    ),
                    resp,
                )
            if role == "forensic":
                return (
                    ForensicBrief(
                        summary="Valuation leaves narrow margin of safety.",
                        claims=[
                            AgentClaim(
                                claim_id="for_1",
                                agent_role="forensic",
                                statement="Catalyst overlooks refining margin swings.",
                                cited_chunk_ids=["REL_Q2", "NEWS_2"],
                            )
                        ],
                    ),
                    resp,
                )
            if role == "red_team":
                return (
                    RedTeamAudit(
                        summary="Both sides cited valid official and media sources.",
                        rulings=[
                            RedTeamRuling(
                                claim_id="cat_1",
                                agent_role="catalyst",
                                status="SURVIVED",
                                reason="Verified by Q2 filing and Livemint.",
                            ),
                            RedTeamRuling(
                                claim_id="for_1",
                                agent_role="forensic",
                                status="SURVIVED",
                                reason="Supported by refining margin report.",
                            ),
                        ],
                    ),
                    resp,
                )
            return (
                ChairThesis(
                    plain_english_summary="Moderate upside balanced by refining volatility.",
                    direction="OUTPERFORM",
                    probability_pct=58,
                    horizon_weeks=4,
                    forecast_statement="58% chance to beat Nifty 50 over 4 weeks.",
                    surviving_claim_ids=["cat_1", "for_1"],
                    cited_chunk_ids=["REL_Q2", "NEWS_1", "NEWS_2"],
                    invalidation_triggers=["Drop below ₹1,250"],
                    disclosures=["Educational research only."],
                ),
                resp,
            )

    orch = DebateOrchestrator(llm_client=CapturingLLM(), settings=Settings(_env_file=None))
    out = orch.run(quant, chunks, horizon_weeks=4)

    # 1. Triage scanned all 45 sources; Catalyst received lean pack (filing + 8 triaged news <= 30)
    assert captured_prompts["triage"].count("[NEWS_") == 44
    assert "<catalyst_case_to_rebut>" in captured_prompts["forensic"]
    assert "cat_1" in captured_prompts["forensic"]
    assert captured_prompts["catalyst"].count("<evidence ") <= 30
    # 3. Chair received ONLY pinned + cited sources (3 chunks), saving major tokens
    assert captured_prompts["chair"].count("<evidence ") == 3
    assert out.chair.probability_pct == 58
