"""Unit tests verifying canonical Pydantic v2 schemas and AGENTS.md contracts."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from veritas.schemas import (
    CatalystBrief,
    ChairThesis,
    CitationVerificationReport,
    EvidenceChunk,
    ForensicBrief,
    Fundamentals,
    PaperAllocation,
    PaperPosition,
    PriceMetrics,
    QuantSnapshot,
    RedTeamAudit,
    ResearchRunResult,
    RunTelemetry,
    ShockInput,
)


def test_quant_snapshot_exact_contract_and_nullable_fundamentals() -> None:
    """QuantSnapshot preserves required AGENTS.md fields and allows nullable fundamentals."""
    snap = QuantSnapshot(
        ticker="RELIANCE",
        instrument_key="NSE_EQ|INE002A01018",
        sector="Energy",
        as_of=date(2026, 12, 9),
        source="upstox",
        price_metrics=PriceMetrics(
            last_close=1285.5,
            return_1m_pct=3.4,
            return_3m_pct=7.2,
            vs_nifty50_3m_pct=2.1,
            annualized_volatility_30d=19.8,
            volume_ratio_20d=1.25,
        ),
        fundamentals=Fundamentals(),
    )

    dumped = snap.model_dump()
    assert dumped["ticker"] == "RELIANCE"
    assert dumped["source"] == "upstox"
    assert dumped["fundamentals"]["pe_ratio"] is None
    assert set(dumped["price_metrics"].keys()) == {
        "last_close",
        "return_1m_pct",
        "return_3m_pct",
        "vs_nifty50_3m_pct",
        "annualized_volatility_30d",
        "volume_ratio_20d",
    }


def test_evidence_chunk_normalizes_naive_datetime_to_utc() -> None:
    """Naive published_at values are normalized to UTC so temporal comparisons remain safe."""
    chunk = EvidenceChunk(
        chunk_id="RELIANCE_filing_q2_c1",
        doc_id="q2_fy26_release",
        ticker="RELIANCE",
        doc_type="quarterly_filing",
        title="Q2 FY26 Results",
        source_name="NSE Corporate Filing",
        source_tier="tier_1_verified",
        url="https://example.com/filing",
        published_at=datetime(2026, 10, 15, 18, 30),
        ingested_via="curated_filings",
        passage_text="Consolidated EBITDA rose 11.2% YoY.",
        security_flags=["unverified_rumour"],
    )
    assert chunk.published_at.tzinfo == UTC


def test_evidence_chunk_rejects_invalid_source_tier_and_flags() -> None:
    """Invalid tier or security flag fails Pydantic validation."""
    with pytest.raises(ValidationError):
        EvidenceChunk(
            chunk_id="c1",
            doc_id="d1",
            ticker="TCS",
            doc_type="news_article",
            title="Test",
            source_name="Test",
            source_tier="tier_9_bogus",  # type: ignore[arg-type]
            published_at=datetime(2026, 12, 1, tzinfo=UTC),
            ingested_via="rss",
            passage_text="Text",
        )


def test_chair_thesis_requires_triggers_and_bounded_probability() -> None:
    """ChairThesis enforces [0, 100] probability and non-empty invalidation triggers."""
    with pytest.raises(ValidationError):
        ChairThesis(
            plain_english_summary="Balanced view.",
            direction="OUTPERFORM",
            probability_pct=120,
            horizon_weeks=4,
            forecast_statement="120% chance",
            invalidation_triggers=["Margin drops below 15%"],
            disclosures=["Educational only"],
        )

    with pytest.raises(ValidationError):
        ChairThesis(
            plain_english_summary="Balanced view.",
            direction="OUTPERFORM",
            probability_pct=60,
            horizon_weeks=4,
            forecast_statement="60% chance",
            invalidation_triggers=[],
            disclosures=["Educational only"],
        )


def test_shock_input_and_research_run_roundtrip() -> None:
    """Full ResearchRunResult serializes and deserializes cleanly."""
    snap = QuantSnapshot(
        ticker="TCS",
        instrument_key="NSE_EQ|INE467B01029",
        sector="IT Services",
        as_of=date(2026, 12, 9),
        source="cache",
        price_metrics=PriceMetrics(last_close=4120.0),
    )
    chunk = EvidenceChunk(
        chunk_id="TCS_filing_c1",
        doc_id="tcs_q2",
        ticker="TCS",
        doc_type="quarterly_filing",
        title="TCS Q2",
        source_name="NSE Filing",
        source_tier="tier_1_verified",
        published_at=datetime(2026, 10, 10, tzinfo=UTC),
        ingested_via="curated_filings",
        passage_text="Operating margin stood at 24.1%.",
    )
    run = ResearchRunResult(
        run_id="run-1",
        ticker="TCS",
        as_of=date(2026, 12, 9),
        quant_snapshot=snap,
        evidence_chunks=[chunk],
        catalyst=CatalystBrief(summary="Upside from deal ramp."),
        forensic=ForensicBrief(summary="Valuation remains elevated."),
        red_team=RedTeamAudit(summary="All cited claims corroborated."),
        chair=ChairThesis(
            plain_english_summary="Steady margin profile.",
            direction="NO_TRADE",
            probability_pct=52,
            horizon_weeks=4,
            forecast_statement="52% probability to outperform Nifty 50 in 4 weeks",
            invalidation_triggers=["Deal TCV drops below $7B"],
            disclosures=["Educational research only. No promised returns. Paper trades only."],
        ),
        citation_report=CitationVerificationReport(
            passed=True,
            total_citations_checked=1,
            valid_citations=1,
            citation_accuracy_pct=100.0,
        ),
        portfolio_allocation=PaperAllocation(
            capital_inr=1_000_000.0,
            positions=[
                PaperPosition(
                    ticker="TCS",
                    sector="IT Services",
                    action="NO_TRADE",
                    weight=0.0,
                    allocation_inr=0.0,
                    rationale="Conviction below 55% threshold.",
                )
            ],
            cash_weight=1.0,
            cash_inr=1_000_000.0,
            no_trade_reasons=["Conviction 52% below minimum 55%"],
            max_single_position_cap=0.20,
            max_sector_cap=0.35,
            max_drawdown_limit=0.10,
        ),
        telemetry=RunTelemetry(
            model_analyst="llama-3.1-8b-instant",
            model_chair="llama-3.3-70b-versatile",
        ),
    )

    payload = run.model_dump_json()
    restored = ResearchRunResult.model_validate_json(payload)
    assert restored.chair.direction == "NO_TRADE"
    assert ShockInput(preset="rate_hike").preset == "rate_hike"
