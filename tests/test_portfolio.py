"""Offline deterministic unit tests for paper portfolio allocator and NO_TRADE gates."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from veritas.config import Settings
from veritas.portfolio.allocator import (
    PortfolioCandidate,
    allocate_single_position,
    compute_position_weight,
    evaluate_no_trade_reasons,
    rebalance_portfolio,
)
from veritas.schemas.debate import (
    ChairThesis,
    CitationVerificationReport,
    ForecastDirection,
    RedTeamAudit,
    RedTeamRuling,
)
from veritas.schemas.evidence import EvidenceChunk, SecurityFlag, SourceTier
from veritas.schemas.market import PriceMetrics, QuantSnapshot


def _make_settings(**overrides: object) -> Settings:
    """Create deterministic Settings for offline tests without live network."""
    defaults: dict[str, object] = {
        "enable_live_network": False,
        "paper_capital_inr": 1_000_000.0,
        "max_single_position_weight": 0.20,
        "max_sector_weight": 0.35,
        "max_drawdown_circuit_breaker": 0.10,
        "min_conviction_for_trade": 55,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_quant(
    ticker: str = "HDFCBANK",
    sector: str = "Financials",
    vol: float | None = 18.0,
) -> QuantSnapshot:
    return QuantSnapshot(
        ticker=ticker,
        instrument_key=f"NSE_EQ|{ticker}",
        sector=sector,
        as_of=date(2026, 12, 9),
        source="upstox",
        price_metrics=PriceMetrics(
            last_close=1750.0,
            return_1m_pct=4.2,
            return_3m_pct=9.5,
            vs_nifty50_3m_pct=3.1,
            annualized_volatility_30d=vol,
            volume_ratio_20d=1.25,
        ),
    )


def _make_chunk(
    chunk_id: str = "chk_t1_1",
    ticker: str = "HDFCBANK",
    source_tier: SourceTier = "tier_1_verified",
    security_flags: list[SecurityFlag] | None = None,
) -> EvidenceChunk:
    return EvidenceChunk(
        chunk_id=chunk_id,
        doc_id=f"doc_{chunk_id}",
        ticker=ticker,
        doc_type="quarterly_filing",
        title="Q2 FY27 Results",
        source_name="NSE Corporate Filing",
        source_tier=source_tier,
        published_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        ingested_via="fixture",
        passage_text="Net interest margin remained stable at 3.5% with steady deposit growth.",
        security_flags=security_flags or [],
    )


def _make_chair(
    direction: ForecastDirection = "OUTPERFORM",
    probability_pct: int = 80,
    cited_chunk_ids: list[str] | None = None,
    surviving_claim_ids: list[str] | None = None,
) -> ChairThesis:
    return ChairThesis(
        plain_english_summary="Strong deposit franchise and clean balance sheet.",
        direction=direction,
        probability_pct=probability_pct,
        horizon_weeks=4,
        forecast_statement="Likely to outperform Nifty 50 over the next 4 weeks.",
        surviving_claim_ids=["c1"] if surviving_claim_ids is None else surviving_claim_ids,
        cited_chunk_ids=["chk_t1_1"] if cited_chunk_ids is None else cited_chunk_ids,
        invalidation_triggers=["NIM compresses below 3.1%."],
        disclosures=["Educational research only; not investment advice."],
    )


def _make_red_team(
    rulings: list[RedTeamRuling] | None = None,
    rejected_claim_ids: list[str] | None = None,
) -> RedTeamAudit:
    default_rulings = [
        RedTeamRuling(
            claim_id="c1",
            agent_role="catalyst",
            status="SURVIVED",
            reason="Corroborated by Tier-1 filing.",
        )
    ]
    return RedTeamAudit(
        summary="Primary growth claim survived audit.",
        rulings=default_rulings if rulings is None else rulings,
        rejected_claim_ids=[] if rejected_claim_ids is None else rejected_claim_ids,
    )


def _make_citation_report(
    *,
    passed: bool = True,
    accuracy: float = 100.0,
    struck_leaks: list[str] | None = None,
    injection_leaks: list[str] | None = None,
) -> CitationVerificationReport:
    return CitationVerificationReport(
        passed=passed,
        total_citations_checked=2,
        valid_citations=2 if passed else 1,
        invalid_chunk_ids=[],
        struck_leaks=struck_leaks or [],
        injection_leaks=injection_leaks or [],
        citation_accuracy_pct=accuracy,
    )


def _make_candidate(
    ticker: str = "HDFCBANK",
    sector: str = "Financials",
    vol: float | None = 18.0,
    direction: ForecastDirection = "OUTPERFORM",
    probability_pct: int = 100,
    source_tier: SourceTier = "tier_1_verified",
    security_flags: list[SecurityFlag] | None = None,
    rulings: list[RedTeamRuling] | None = None,
    rejected_claim_ids: list[str] | None = None,
    citation_report: CitationVerificationReport | None = None,
    cited_chunk_ids: list[str] | None = None,
) -> PortfolioCandidate:
    chunk = _make_chunk(
        chunk_id=f"chk_{ticker}_1",
        ticker=ticker,
        source_tier=source_tier,
        security_flags=security_flags,
    )
    return PortfolioCandidate(
        quant=_make_quant(ticker=ticker, sector=sector, vol=vol),
        evidence_chunks=[chunk],
        red_team=_make_red_team(rulings=rulings, rejected_claim_ids=rejected_claim_ids),
        chair=_make_chair(
            direction=direction,
            probability_pct=probability_pct,
            cited_chunk_ids=[chunk.chunk_id] if cited_chunk_ids is None else cited_chunk_ids,
        ),
        citation_report=citation_report or _make_citation_report(),
    )


def test_strong_conviction_clean_citations_allocates_within_cap_and_scales_by_vol() -> None:
    settings = _make_settings()
    modest_candidate = _make_candidate(
        ticker="ITC",
        sector="FMCG",
        vol=15.0,
        probability_pct=56,
        source_tier="tier_2_media",
    )
    low_vol_candidate = _make_candidate(
        ticker="TCS",
        sector="IT",
        vol=15.0,
        probability_pct=72,
        source_tier="tier_2_media",
    )
    high_vol_candidate = _make_candidate(
        ticker="ADANIENT",
        sector="Industrials",
        vol=45.0,
        probability_pct=72,
        source_tier="tier_1_verified",
    )

    modest_alloc = allocate_single_position(modest_candidate, settings=settings)
    low_vol_alloc = allocate_single_position(low_vol_candidate, settings=settings)
    high_vol_alloc = allocate_single_position(high_vol_candidate, settings=settings)

    assert low_vol_alloc.no_trade_reasons == []
    assert high_vol_alloc.no_trade_reasons == []
    modest_pos = modest_alloc.positions[0]
    low_pos = low_vol_alloc.positions[0]
    high_pos = high_vol_alloc.positions[0]

    assert modest_pos.action == "ALLOCATE"
    assert low_pos.action == "ALLOCATE"
    assert high_pos.action == "ALLOCATE"
    assert 0.02 <= low_pos.weight <= settings.max_single_position_weight
    assert 0.02 <= high_pos.weight <= settings.max_single_position_weight
    # 56% conviction starts around 6% (0.06); 70%+ hits full cap (0.20) or vol-damped (0.0889)
    assert modest_pos.weight == pytest.approx(0.06)
    assert low_pos.weight == pytest.approx(0.20)
    assert high_pos.weight == pytest.approx(0.0889)
    assert high_pos.weight < low_pos.weight
    assert low_vol_alloc.cash_inr + low_pos.allocation_inr == pytest.approx(
        settings.paper_capital_inr
    )


def test_compute_position_weight_handles_bounds_drawdown_damper_and_missing_vol() -> None:
    settings = _make_settings()

    # Edge <= 0 -> 0.0
    assert compute_position_weight(
        _make_quant(vol=20.0), _make_chair(probability_pct=50), settings
    ) == 0.0

    # Low positive edge + high vol clamps up to 0.02 floor
    low_edge_weight = compute_position_weight(
        _make_quant(vol=60.0), _make_chair(probability_pct=55), settings
    )
    assert low_edge_weight == 0.02

    # Missing vol defaults to 25.0, conviction 100% -> 0.20 * 1.0 * (20/25) = 0.16
    missing_vol_weight = compute_position_weight(
        _make_quant(vol=None), _make_chair(probability_pct=100), settings
    )
    assert missing_vol_weight == pytest.approx(0.16)

    # Half circuit breaker drawdown (5%) applies 0.5x damper -> 0.16 * 0.5 = 0.08
    damped_weight = compute_position_weight(
        _make_quant(vol=None),
        _make_chair(probability_pct=100),
        settings,
        current_drawdown_pct=0.05,
    )
    assert damped_weight == pytest.approx(0.08)


@pytest.mark.parametrize("direction", ["NO_TRADE", "NEUTRAL", "UNDERPERFORM"])
def test_no_trade_gate_non_outperform_directions(direction: ForecastDirection) -> None:
    settings = _make_settings()
    candidate = _make_candidate(direction=direction, probability_pct=85)
    alloc = allocate_single_position(candidate, settings=settings)

    assert alloc.positions[0].action == "NO_TRADE"
    assert alloc.positions[0].weight == 0.0
    assert alloc.positions[0].allocation_inr == 0.0
    assert alloc.cash_weight == 1.0
    assert alloc.cash_inr == settings.paper_capital_inr
    assert any(direction in reason for reason in alloc.no_trade_reasons)


def test_no_trade_gate_low_conviction() -> None:
    settings = _make_settings(min_conviction_for_trade=55)
    candidate = _make_candidate(probability_pct=54)
    alloc = allocate_single_position(candidate, settings=settings)

    assert alloc.positions[0].action == "NO_TRADE"
    assert alloc.positions[0].weight == 0.0
    assert any("54%" in reason for reason in alloc.no_trade_reasons)


@pytest.mark.parametrize(
    "report",
    [
        _make_citation_report(passed=False, accuracy=100.0),
        _make_citation_report(passed=True, accuracy=100.0, struck_leaks=["c_struck"]),
        _make_citation_report(passed=True, accuracy=100.0, injection_leaks=["chk_inj"]),
        _make_citation_report(passed=True, accuracy=79.9),
    ],
)
def test_no_trade_gate_citation_and_integrity_failures(
    report: CitationVerificationReport,
) -> None:
    settings = _make_settings()
    candidate = _make_candidate(citation_report=report)
    alloc = allocate_single_position(candidate, settings=settings)

    assert alloc.positions[0].action == "NO_TRADE"
    assert alloc.positions[0].weight == 0.0
    assert any("Citation" in reason for reason in alloc.no_trade_reasons)


def test_no_trade_gate_all_claims_struck() -> None:
    settings = _make_settings()
    rulings = [
        RedTeamRuling(
            claim_id="c1",
            agent_role="catalyst",
            status="STRUCK_FROM_RECORD",
            reason="Cherry-picked single quarter.",
        ),
        RedTeamRuling(
            claim_id="c2",
            agent_role="forensic",
            status="STRUCK_FROM_RECORD",
            reason="Uncorroborated rumour.",
        ),
    ]
    candidate = _make_candidate(rulings=rulings, rejected_claim_ids=["c1", "c2"])
    alloc = allocate_single_position(candidate, settings=settings)

    assert alloc.positions[0].action == "NO_TRADE"
    assert alloc.positions[0].weight == 0.0
    assert any("struck" in reason.lower() for reason in alloc.no_trade_reasons)


def test_no_trade_gate_tier3_unverified_only_and_flagged_media() -> None:
    settings = _make_settings()

    tier3_candidate = _make_candidate(source_tier="tier_3_unverified")
    tier3_alloc = allocate_single_position(tier3_candidate, settings=settings)
    assert tier3_alloc.positions[0].action == "NO_TRADE"
    assert tier3_alloc.positions[0].weight == 0.0
    assert any("tier_1_verified" in reason for reason in tier3_alloc.no_trade_reasons)

    flagged_t2_candidate = _make_candidate(
        source_tier="tier_2_media",
        security_flags=["unverified_rumour"],
    )
    flagged_alloc = allocate_single_position(flagged_t2_candidate, settings=settings)
    assert flagged_alloc.positions[0].action == "NO_TRADE"
    assert flagged_alloc.positions[0].weight == 0.0


def test_no_trade_gate_drawdown_circuit_breaker() -> None:
    settings = _make_settings(max_drawdown_circuit_breaker=0.10)
    candidate = _make_candidate(probability_pct=95)

    reasons = evaluate_no_trade_reasons(
        quant=candidate.quant,
        evidence_chunks=candidate.evidence_chunks,
        red_team=candidate.red_team,
        chair=candidate.chair,
        citation_report=candidate.citation_report,
        settings=settings,
        current_drawdown_pct=0.10,
    )
    assert any("circuit breaker" in reason.lower() for reason in reasons)

    alloc = allocate_single_position(candidate, settings=settings, current_drawdown_pct=0.11)
    assert alloc.positions[0].action == "NO_TRADE"
    assert alloc.positions[0].weight == 0.0
    assert alloc.cash_weight == 1.0


def test_rebalance_portfolio_enforces_sector_cap_with_rounding_safety() -> None:
    settings = _make_settings()
    # Three Financials stocks each targeting full 20% (100% conviction, 18% vol <= 20%)
    candidates = [
        _make_candidate(ticker="HDFCBANK", sector="Financials", vol=18.0, probability_pct=100),
        _make_candidate(ticker="ICICIBANK", sector="Financials", vol=18.0, probability_pct=100),
        _make_candidate(ticker="SBIN", sector="Financials", vol=18.0, probability_pct=100),
    ]

    alloc = rebalance_portfolio(candidates, settings=settings)

    assert len(alloc.positions) == 3
    assert all(pos.action == "ALLOCATE" for pos in alloc.positions)
    assert all(pos.weight <= settings.max_single_position_weight for pos in alloc.positions)

    sector_sum = sum(pos.weight for pos in alloc.positions)
    assert sector_sum <= settings.max_sector_weight + 1e-9
    assert sector_sum == pytest.approx(0.35, abs=0.0002)

    total_alloc_inr = sum(pos.allocation_inr for pos in alloc.positions)
    assert alloc.cash_inr >= 0.0
    assert abs((alloc.cash_inr + total_alloc_inr) - alloc.capital_inr) <= 1.0
    assert alloc.cash_weight == pytest.approx(1.0 - sector_sum, abs=0.0001)


def test_rebalance_portfolio_enforces_total_cap_and_excludes_no_trade_candidates() -> None:
    settings = _make_settings(paper_capital_inr=1_000_000.0)
    # 6 strong stocks across 3 sectors (raw 20% each -> 35% per sector -> 105% -> scaled to 100%)
    # plus 1 NO_TRADE stock in Financials that must stay 0.0 and not dilute Financials cap.
    candidates = [
        _make_candidate(ticker="HDFCBANK", sector="Financials", vol=16.0, probability_pct=100),
        _make_candidate(ticker="ICICIBANK", sector="Financials", vol=16.0, probability_pct=100),
        _make_candidate(
            ticker="AXISBANK",
            sector="Financials",
            vol=16.0,
            probability_pct=90,
            source_tier="tier_3_unverified",
        ),
        _make_candidate(ticker="TCS", sector="IT", vol=16.0, probability_pct=100),
        _make_candidate(ticker="INFY", sector="IT", vol=16.0, probability_pct=100),
        _make_candidate(ticker="RELIANCE", sector="Energy", vol=16.0, probability_pct=100),
        _make_candidate(ticker="ONGC", sector="Energy", vol=16.0, probability_pct=100),
    ]

    alloc = rebalance_portfolio(candidates, settings=settings)
    by_ticker = {pos.ticker: pos for pos in alloc.positions}

    assert by_ticker["AXISBANK"].action == "NO_TRADE"
    assert by_ticker["AXISBANK"].weight == 0.0
    assert by_ticker["AXISBANK"].allocation_inr == 0.0
    assert any("AXISBANK:" in reason for reason in alloc.no_trade_reasons)

    total_weight = sum(pos.weight for pos in alloc.positions)
    assert total_weight <= 1.0 + 1e-9
    assert total_weight == pytest.approx(1.0, abs=0.0005)

    for sector in ("Financials", "IT", "Energy"):
        sec_weight = sum(pos.weight for pos in alloc.positions if pos.sector == sector)
        assert sec_weight <= settings.max_sector_weight + 1e-9

    total_alloc_inr = sum(pos.allocation_inr for pos in alloc.positions)
    assert alloc.cash_inr >= 0.0
    assert abs((alloc.cash_inr + total_alloc_inr) - alloc.capital_inr) <= 1.0


def test_rebalance_portfolio_empty_candidates_returns_all_cash() -> None:
    settings = _make_settings()
    alloc = rebalance_portfolio([], settings=settings)

    assert alloc.positions == []
    assert alloc.cash_weight == 1.0
    assert alloc.cash_inr == settings.paper_capital_inr
    assert alloc.no_trade_reasons == []
    assert len(alloc.stress_tests) == 3
    assert all(s.portfolio_impact_pct == 0.0 for s in alloc.stress_tests)


def test_allocate_single_position_attaches_three_stress_scenarios() -> None:
    settings = _make_settings()
    alloc = allocate_single_position(
        _make_candidate(ticker="HDFCBANK", sector="Financials", vol=18.0, probability_pct=75),
        settings=settings,
    )
    assert alloc.positions[0].action == "ALLOCATE"
    assert alloc.cash_inr < settings.paper_capital_inr
    assert len(alloc.stress_tests) == 3
    assert all(not s.breaches_drawdown_limit for s in alloc.stress_tests)
