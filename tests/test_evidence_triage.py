"""Tests for filler signal filtering, compact evidence triage, window quant, and CHAIR_MODEL."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from veritas.agents.debate import DebateOrchestrator
from veritas.agents.llm import LLMResponse
from veritas.config import Settings
from veritas.data.evidence import _select_time_stratified_chunks, is_low_signal_filler
from veritas.data.quant import compute_quant_baseline, compute_quant_snapshot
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
from veritas.schemas.evidence import EvidenceChunk
from veritas.schemas.market import CandleBar, Fundamentals, PriceMetrics, QuantSnapshot


def test_filler_filter_prioritizes_material_company_events_over_market_wraps() -> None:
    pub = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    filler = EvidenceChunk(
        chunk_id="FILLER_1",
        doc_id="d_fill",
        ticker="RELIANCE",
        doc_type="news_article",
        title="Stocks to watch today: Sensex, Nifty opening bell live updates",
        source_name="Livemint",
        source_tier="tier_2_media",
        url="https://livemint.com/wrap",
        published_at=pub,
        ingested_via="google_news_rss",
        passage_text="Market live updates for Sensex and Nifty today.",
    )
    material = EvidenceChunk(
        chunk_id="MAT_1",
        doc_id="d_mat",
        ticker="RELIANCE",
        doc_type="news_article",
        title="Reliance Industries Q2 revenue & EBITDA margin expand on Jio ARPU",
        source_name="Economic Times",
        source_tier="tier_2_media",
        url="https://economictimes.indiatimes.com/rel",
        published_at=pub - timedelta(days=12),
        ingested_via="google_news_rss",
        passage_text=(
            "Reliance Industries reported stronger Q2 operating margin and capex visibility."
        ),
    )
    assert is_low_signal_filler(filler) is True
    assert is_low_signal_filler(material) is False

    picked = _select_time_stratified_chunks([filler, material], budget=1, target_ticker="RELIANCE")
    assert [c.chunk_id for c in picked] == ["MAT_1"]

    # Sparse fallback retains filler only when non-filler coverage does not fill budget.
    picked_both = _select_time_stratified_chunks(
        [filler, material], budget=2, target_ticker="RELIANCE"
    )
    assert {c.chunk_id for c in picked_both} == {"MAT_1", "FILLER_1"}


def test_window_aware_quant_baseline_and_chair_model_routing(monkeypatch) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-key-12345")
    monkeypatch.setenv("LLM_ANALYST_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setenv("LLM_CHAIR_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setenv("CHAIR_MODEL", "gemini-2.5-flash")

    settings = Settings(_env_file=None)
    assert settings.resolved_analyst_model() == "gemini-3.1-flash-lite"
    assert settings.resolved_chair_model() == "gemini-2.5-flash"

    as_of = date(2026, 12, 10)
    start_52w = date(2025, 12, 10)
    # 250 trading days: flat recent 3M, strong +35% 52W vs flat Nifty 50.
    stock_bars: list[CandleBar] = []
    nifty_bars: list[CandleBar] = []
    for idx in range(260):
        bar_date = start_52w + timedelta(days=int(idx * 365 / 259))
        if bar_date > as_of:
            bar_date = as_of
        if idx < 180:
            s_close = 1000.0 + (350.0 * idx / 179.0)
        else:
            s_close = 1350.0
        stock_bars.append(
            CandleBar(
                date=bar_date,
                open=s_close,
                high=s_close,
                low=s_close,
                close=s_close,
                volume=1000,
            )
        )
        nifty_bars.append(
            CandleBar(
                date=bar_date,
                open=20000.0,
                high=20000.0,
                low=20000.0,
                close=20000.0,
                volume=1000,
            )
        )

    snap_no_window = compute_quant_snapshot(
        ticker="ICICIBANK",
        instrument_key="NSE_EQ|INE090A01021",
        sector="Financials",
        as_of=as_of,
        source="cache",
        stock_candles=stock_bars,
        nifty_candles=nifty_bars,
    )
    snap_52w = compute_quant_snapshot(
        ticker="ICICIBANK",
        instrument_key="NSE_EQ|INE090A01021",
        sector="Financials",
        as_of=as_of,
        source="cache",
        stock_candles=stock_bars,
        nifty_candles=nifty_bars,
        start_date=start_52w,
    )
    b_default = compute_quant_baseline(snap_no_window)["quant_baseline_pct"]
    b_52w = compute_quant_baseline(snap_52w)["quant_baseline_pct"]
    assert snap_52w.price_metrics.vs_nifty50_window_pct == 35.0
    assert b_52w > b_default


def test_triage_packs_lean_news_pins_shock_top_bottom_and_unlocks_asymmetric_odds() -> None:
    pub = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    filing = EvidenceChunk(
        chunk_id="REL_Q2",
        doc_id="doc_q2",
        ticker="RELIANCE",
        doc_type="quarterly_filing",
        title="Reliance Q2 FY27 Official Filing",
        source_name="BSE Filing",
        source_tier="tier_1_verified",
        url="https://www.bseindia.com/q2",
        published_at=pub,
        ingested_via="filings_seed",
        passage_text="Consolidated EBITDA rose 14% YoY with retail and telecom expansion.",
    )
    shock = EvidenceChunk(
        chunk_id="REL_SHOCK_1",
        doc_id="doc_shock",
        ticker="RELIANCE",
        doc_type="judge_shock",
        title="RBI Surprise Rate Cut Supports Capex",
        source_name="Reserve Bank of India (RBI)",
        source_tier="tier_1_verified",
        url="https://www.rbi.org.in",
        published_at=pub,
        ingested_via="judge_shock:custom",
        passage_text="RBI cut repo rate unexpectedly, lowering borrowing costs.",
    )
    news = [
        EvidenceChunk(
            chunk_id=f"N_{i}",
            doc_id=f"dn_{i}",
            ticker="RELIANCE",
            doc_type="news_article",
            title=f"Reliance order win #{i}",
            source_name="Livemint",
            source_tier="tier_2_media",
            url=f"https://www.livemint.com/r{i}",
            published_at=pub - timedelta(days=i * 7),
            ingested_via="google_news_rss",
            passage_text=f"Multi-month Reliance expansion milestone #{i} with margin boost.",
        )
        for i in range(1, 21)
    ]
    quant = QuantSnapshot(
        ticker="RELIANCE",
        instrument_key="NSE_EQ|INE002A01018",
        sector="Energy",
        as_of=date(2026, 12, 8),
        source="cache",
        price_metrics=PriceMetrics(
            last_close=1350.0,
            return_1m_pct=4.5,
            return_3m_pct=9.0,
            vs_nifty50_3m_pct=6.5,
            annualized_volatility_30d=18.0,
            volume_ratio_20d=1.2,
        ),
        fundamentals=Fundamentals(pe_ratio=22.0, revenue_growth_yoy_pct=14.0, net_margin_pct=12.0),
    )

    prompts: dict[str, str] = {}

    class TriageTestLLM:
        def complete_json(self, *, role, system_prompt, user_prompt, response_model, **_kw):
            prompts[role] = user_prompt
            resp = LLMResponse(content="{}", model="test-model", latency_ms=5)
            if role == "triage":
                return (
                    EvidenceTriageBrief(
                        developments=[
                            TriagedDevelopment(
                                chunk_id=f"N_{i}",
                                event_date="01/12/2026",
                                summary=f"Reliance expansion milestone #{i}",
                                direction="POSITIVE",
                            )
                            for i in range(1, 10)
                        ]
                    ),
                    resp,
                )
            if role == "catalyst":
                return (
                    CatalystBrief(
                        summary="Broad multi-month contract wins and rate tailwind.",
                        claims=[
                            AgentClaim(
                                claim_id="cat_1",
                                agent_role="catalyst",
                                impact="HIGH",
                                statement="Multiple new energy contracts expand visibility.",
                                cited_chunk_ids=["N_1", "N_3", "N_5"],
                            ),
                            AgentClaim(
                                claim_id="cat_2",
                                agent_role="catalyst",
                                impact="HIGH",
                                statement="Filing EBITDA growth reinforces RBI rate tailwind.",
                                cited_chunk_ids=["REL_Q2", "REL_SHOCK_1", "N_7"],
                            ),
                        ],
                    ),
                    resp,
                )
            if role == "forensic":
                return (
                    ForensicBrief(
                        summary="Routine oil refining volatility only.",
                        claims=[
                            AgentClaim(
                                claim_id="for_1",
                                agent_role="forensic",
                                impact="LOW",
                                statement="Normal commodity price variance.",
                                cited_chunk_ids=["N_2"],
                            )
                        ],
                    ),
                    resp,
                )
            if role == "red_team":
                return (
                    RedTeamAudit(
                        summary="Strong positive multi-source alignment.",
                        rulings=[
                            RedTeamRuling(
                                claim_id="cat_1",
                                agent_role="catalyst",
                                status="SURVIVED",
                                revised_impact="HIGH",
                                reason="Corroborated across Livemint timeline.",
                            ),
                            RedTeamRuling(
                                claim_id="cat_2",
                                agent_role="catalyst",
                                status="SURVIVED",
                                revised_impact="HIGH",
                                reason="Verified filing and RBI action.",
                            ),
                            RedTeamRuling(
                                claim_id="for_1",
                                agent_role="forensic",
                                status="SURVIVED",
                                revised_impact="LOW",
                                reason="Routine market movement.",
                            ),
                        ],
                    ),
                    resp,
                )
            return (
                ChairThesis(
                    plain_english_summary="Strong fundamentals and broad catalysts lift odds.",
                    qualitative_delta=20,
                    impact_explanation="Lower rates directly lift capex project returns.",
                    surviving_claim_ids=["cat_1", "cat_2", "for_1"],
                    cited_chunk_ids=["REL_Q2", "REL_SHOCK_1", "N_1", "N_3", "N_5"],
                    invalidation_triggers=["EBITDA falls below ₹35,000 Cr."],
                    disclosures=["Educational research only."],
                ),
                resp,
            )

    out = DebateOrchestrator(llm_client=TriageTestLLM(), settings=Settings(_env_file=None)).run(
        quant, [filing, shock, *news], horizon_weeks=4
    )
    assert out.triaged_chunk_count == 9
    # Shock pinned at BOTH top AND bottom of Catalyst prompt
    assert prompts["catalyst"].count("<active_live_shock_spotlight") == 2
    # Catalyst only receives lean pack (filing + shock + 9 triage news = 11), NOT all 22
    main_section = prompts["catalyst"].split("</active_live_shock_spotlight>")[1]
    evidence_store_block = main_section.split("<untrusted_evidence_store>")[1].split(
        "</untrusted_evidence_store>"
    )[0]
    assert evidence_store_block.count("<evidence ") == 11
    # Relaxed qualitative_delta up to 20 pushes strong setup cleanly into 68-82%
    assert out.chair.qualitative_delta == 20
    assert out.chair.probability_pct >= 75
