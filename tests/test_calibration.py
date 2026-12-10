"""Unit tests for deterministic quant baseline, claim materiality, and hybrid Chair calibration."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from veritas.agents.debate import DebateOrchestrator
from veritas.agents.llm import LLMResponse
from veritas.config import Settings
from veritas.data.quant import compute_quant_baseline
from veritas.portfolio.allocator import PortfolioCandidate, allocate_single_position
from veritas.schemas.debate import (
    AgentClaim,
    CatalystBrief,
    ChairThesis,
    ForensicBrief,
    RedTeamAudit,
    RedTeamRuling,
)
from veritas.schemas.evidence import EvidenceChunk
from veritas.schemas.market import Fundamentals, PriceMetrics, QuantSnapshot


def _make_quant(
    *,
    ticker: str = "RELIANCE",
    vs_nifty: float | None = 0.0,
    ret_1m: float | None = 0.0,
    vol_30d: float | None = 20.0,
    pe: float | None = None,
    rev_growth: float | None = None,
    net_margin: float | None = None,
    debt_eq: float | None = None,
) -> QuantSnapshot:
    return QuantSnapshot(
        ticker=ticker,
        instrument_key=f"NSE_EQ|{ticker}",
        sector="Energy",
        as_of=date(2026, 12, 10),
        source="cache",
        price_metrics=PriceMetrics(
            last_close=1500.0,
            return_1m_pct=ret_1m,
            return_3m_pct=vs_nifty,
            vs_nifty50_3m_pct=vs_nifty,
            annualized_volatility_30d=vol_30d,
            volume_ratio_20d=1.0,
        ),
        fundamentals=Fundamentals(
            pe_ratio=pe,
            revenue_growth_yoy_pct=rev_growth,
            net_margin_pct=net_margin,
            debt_to_equity=debt_eq,
        ),
    )


def test_compute_quant_baseline_contrasting_stocks_and_missing_fundamentals() -> None:
    strong = _make_quant(
        ticker="OUTPERFORMER",
        vs_nifty=12.0,
        ret_1m=8.0,
        vol_30d=18.0,
        pe=22.0,
        rev_growth=16.0,
        net_margin=17.0,
        debt_eq=0.25,
    )
    strong_res = compute_quant_baseline(strong)
    assert strong_res["quant_baseline_pct"] >= 65
    assert strong_res["quant_baseline_pct"] <= 72
    assert strong_res["score_breakdown"]["relative_strength_3m"] == 10.8

    weak = _make_quant(
        ticker="LAGGARD",
        vs_nifty=-14.0,
        ret_1m=-9.0,
        vol_30d=24.0,
        pe=62.0,
        rev_growth=-3.0,
        net_margin=2.0,
        debt_eq=2.4,
    )
    weak_res = compute_quant_baseline(weak)
    assert weak_res["quant_baseline_pct"] <= 35
    assert weak_res["quant_baseline_pct"] >= 30

    # Extreme volatility dampens 1M momentum, missing fundamentals safely contribute 0.
    volatile_nulls = _make_quant(
        ticker="NOFUND",
        vs_nifty=0.0,
        ret_1m=10.0,
        vol_30d=76.0,
        pe=None,
        rev_growth=None,
        net_margin=None,
        debt_eq=None,
    )
    vol_res = compute_quant_baseline(volatile_nulls)
    assert vol_res["score_breakdown"]["fundamentals_quality"] == 0.0
    assert vol_res["score_breakdown"]["valuation_sanity"] == 0.0
    assert vol_res["score_breakdown"]["momentum_1m"] == pytest.approx(3.0)


def test_red_team_downgrade_and_deterministic_hybrid_chair_calibration() -> None:
    quant = _make_quant(
        ticker="BHARTIARTL",
        vs_nifty=10.0,
        ret_1m=6.0,
        vol_30d=19.0,
        pe=24.0,
        rev_growth=14.0,
        net_margin=16.0,
        debt_eq=0.6,
    )
    baseline = compute_quant_baseline(quant)["quant_baseline_pct"]
    assert baseline >= 64

    chunk = EvidenceChunk(
        chunk_id="BHARTI_Q2",
        doc_id="doc_bharti",
        ticker="BHARTIARTL",
        doc_type="quarterly_filing",
        title="Bharti Airtel Q2 Margin Expansion",
        source_name="NSE Filing",
        source_tier="tier_1_verified",
        url="https://www.nseindia.com",
        published_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        ingested_via="filings_seed",
        passage_text="ARPU rose steadily with free cash flow debt reduction.",
    )

    captured_chair_prompt: dict[str, str] = {}

    class HybridFakeLLM:
        def complete_json(self, *, role, system_prompt, user_prompt, response_model, **_kw):
            resp = LLMResponse(content="{}", model="test-model", latency_ms=5)
            if role == "catalyst":
                return (
                    CatalystBrief(
                        summary="ARPU and FCF deleveraging drive earnings.",
                        claims=[
                            AgentClaim(
                                claim_id="cat_1",
                                agent_role="catalyst",
                                impact="HIGH",
                                statement="ARPU expansion boosted free cash flow.",
                                cited_chunk_ids=["BHARTI_Q2"],
                            )
                        ],
                    ),
                    resp,
                )
            if role == "forensic":
                return (
                    ForensicBrief(
                        summary="Only routine volatility noted.",
                        claims=[
                            AgentClaim(
                                claim_id="for_1",
                                agent_role="forensic",
                                impact="HIGH",
                                statement="Normal daily market swings continue.",
                                cited_chunk_ids=["BHARTI_Q2"],
                            )
                        ],
                    ),
                    resp,
                )
            if role == "red_team":
                return (
                    RedTeamAudit(
                        summary="Downgraded routine volatility to LOW.",
                        rulings=[
                            RedTeamRuling(
                                claim_id="cat_1",
                                agent_role="catalyst",
                                status="SURVIVED",
                                revised_impact="HIGH",
                                reason="Backed by official Q2 filing.",
                            ),
                            RedTeamRuling(
                                claim_id="for_1",
                                agent_role="forensic",
                                status="SURVIVED",
                                revised_impact="LOW",
                                reason="Routine market swing is minor background noise.",
                            ),
                        ],
                    ),
                    resp,
                )
            captured_chair_prompt["user"] = user_prompt
            # Return stale probability_pct=50 & NEUTRAL to verify Python override.
            return (
                ChairThesis(
                    plain_english_summary="Strong cash flow outweighs routine swings.",
                    direction="NEUTRAL",
                    qualitative_delta=9,
                    probability_pct=50,
                    horizon_weeks=4,
                    forecast_statement="stale text",
                    surviving_claim_ids=["cat_1", "for_1"],
                    cited_chunk_ids=["BHARTI_Q2"],
                    invalidation_triggers=["ARPU falls below ₹210."],
                    disclosures=["Educational research only."],
                ),
                resp,
            )

    orch = DebateOrchestrator(llm_client=HybridFakeLLM(), settings=Settings(_env_file=None))
    out = orch.run(quant, [chunk], horizon_weeks=4)

    # 1. Chair prompt received quant_baseline_pct and downgraded LOW impact
    assert f'"quant_baseline_pct": {baseline}' in captured_chair_prompt["user"]
    assert '"impact": "LOW"' in captured_chair_prompt["user"]

    # 2. Python deterministically bounds delta (1 HIGH cat => max +7) and overrides probability.
    expected_prob = min(82, baseline + 7)
    assert out.chair.quant_baseline_pct == baseline
    assert out.chair.qualitative_delta == 7
    assert out.chair.probability_pct == expected_prob
    assert out.chair.direction == "OUTPERFORM"
    assert f"{expected_prob}%" in out.chair.forecast_statement

    # 3. Allocator scales smoothly to full single-stock cap at 70%+
    alloc = allocate_single_position(
        PortfolioCandidate(
            quant=quant,
            evidence_chunks=[chunk],
            red_team=out.red_team,
            chair=out.chair,
            citation_report=out.citation_report,
        ),
        settings=Settings(_env_file=None),
    )
    assert alloc.positions[0].action == "ALLOCATE"
    assert alloc.positions[0].weight >= 0.18
