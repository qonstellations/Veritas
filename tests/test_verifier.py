"""Offline deterministic tests for zero-hallucination citation and audit verification."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from veritas.agents.verifier import find_uncited_analyst_claims, verify_debate_citations
from veritas.schemas.debate import (
    AgentClaim,
    CatalystBrief,
    ChairThesis,
    ForensicBrief,
    RedTeamAudit,
    RedTeamRuling,
)
from veritas.schemas.evidence import EvidenceChunk, SecurityFlag, SourceTier


def _make_chunk(
    chunk_id: str,
    *,
    source_tier: SourceTier = "tier_1_verified",
    security_flags: list[SecurityFlag] | None = None,
) -> EvidenceChunk:
    """Create a deterministic EvidenceChunk fixture for verifier tests."""
    return EvidenceChunk(
        chunk_id=chunk_id,
        doc_id=f"doc_{chunk_id}",
        ticker="TCS",
        doc_type="quarterly_filing",
        title=f"Evidence {chunk_id}",
        source_name="NSE Corporate Filing",
        source_tier=source_tier,
        url="https://example.com/evidence",
        published_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        ingested_via="test_fixture",
        passage_text="Operating margin held steady at 24.1%.",
        security_flags=list(security_flags) if security_flags else [],
    )


def _make_chair(
    *,
    surviving_claim_ids: list[str] | None = None,
    cited_chunk_ids: list[str] | None = None,
) -> ChairThesis:
    """Create a valid ChairThesis fixture."""
    return ChairThesis(
        plain_english_summary="Balanced steady margin outlook.",
        direction="OUTPERFORM",
        probability_pct=62,
        horizon_weeks=4,
        forecast_statement="62% chance to outperform Nifty 50 over 4 weeks.",
        surviving_claim_ids=list(surviving_claim_ids) if surviving_claim_ids is not None else [],
        cited_chunk_ids=list(cited_chunk_ids) if cited_chunk_ids is not None else [],
        invalidation_triggers=["Operating margin falls below 22%."],
        disclosures=["Educational research only. No promised returns. Paper trades only."],
    )


def test_valid_citations_pass_with_full_accuracy_and_zero_leaks() -> None:
    """Valid citations across all four agents pass with 100.0% accuracy and zero leaks."""
    chunks = [
        _make_chunk("TCS_Q2_C1"),
        _make_chunk("TCS_Q2_C2"),
        _make_chunk(
            "TCS_RUMOUR_C3",
            source_tier="tier_3_unverified",
            security_flags=["unverified_rumour"],
        ),
    ]
    catalyst = CatalystBrief(
        summary="Deal pipeline expansion.",
        claims=[
            AgentClaim(
                claim_id="cat_1",
                agent_role="catalyst",
                statement="Large BFSI deal wins expand revenue visibility.",
                cited_chunk_ids=["TCS_Q2_C1"],
            ),
            AgentClaim(
                claim_id="cat_struck",
                agent_role="catalyst",
                statement="Unverified social chatter hints at surprise dividend.",
                cited_chunk_ids=["TCS_RUMOUR_C3"],
            ),
        ],
    )
    forensic = ForensicBrief(
        summary="Margin headwinds from wage resets.",
        claims=[
            AgentClaim(
                claim_id="for_1",
                agent_role="forensic",
                statement="Subcontracting costs remain elevated.",
                cited_chunk_ids=["TCS_Q2_C2"],
                quant_refs=["net_margin_pct"],
            ),
        ],
    )
    red_team = RedTeamAudit(
        summary="Struck single-source rumour claim.",
        rulings=[
            RedTeamRuling(
                claim_id="cat_1",
                agent_role="catalyst",
                status="SURVIVED",
                reason="Corroborated by tier-1 filing.",
            ),
            RedTeamRuling(
                claim_id="cat_struck",
                agent_role="catalyst",
                status="STRUCK_FROM_RECORD",
                reason="Single-source tier_3_unverified rumour.",
                flagged_chunk_ids=["TCS_RUMOUR_C3"],
            ),
            RedTeamRuling(
                claim_id="for_1",
                agent_role="forensic",
                status="SURVIVED",
                reason="Supported by filing disclosures.",
            ),
        ],
        rejected_claim_ids=["cat_struck"],
    )
    chair = _make_chair(
        surviving_claim_ids=["cat_1", "for_1"],
        cited_chunk_ids=["TCS_Q2_C1", "TCS_Q2_C2"],
    )

    sanitized_chair, report = verify_debate_citations(
        chunks, catalyst, forensic, red_team, chair
    )

    assert report.passed is True
    assert report.total_citations_checked == 6
    assert report.valid_citations == 6
    assert report.invalid_chunk_ids == []
    assert report.struck_leaks == []
    assert report.injection_leaks == []
    assert report.citation_accuracy_pct == 100.0
    assert sanitized_chair.cited_chunk_ids == ["TCS_Q2_C1", "TCS_Q2_C2"]
    assert sanitized_chair.surviving_claim_ids == ["cat_1", "for_1"]


@pytest.mark.parametrize("offending_role", ["catalyst", "forensic", "red_team", "chair"])
def test_fabricated_or_out_of_window_chunk_id_caught_across_agents(
    offending_role: str,
) -> None:
    """Missing or future-window chunk_ids in any role fail verification and lower accuracy."""
    chunks = [_make_chunk("TCS_Q2_C1")]

    catalyst_cids = (
        ["TCS_Q2_C1", "FUTURE_LEAK_1"] if offending_role == "catalyst" else ["TCS_Q2_C1"]
    )
    forensic_cids = (
        ["TCS_Q2_C1", "FAKE_FOR_1"] if offending_role == "forensic" else ["TCS_Q2_C1"]
    )
    red_team_cids = ["FAKE_RT_1"] if offending_role == "red_team" else []
    chair_cids = ["TCS_Q2_C1", "FAKE_CHAIR_1"] if offending_role == "chair" else ["TCS_Q2_C1"]

    catalyst = CatalystBrief(
        summary="Upside view.",
        claims=[
            AgentClaim(
                claim_id="cat_1",
                agent_role="catalyst",
                statement="Order book grew.",
                cited_chunk_ids=catalyst_cids,
            )
        ],
    )
    forensic = ForensicBrief(
        summary="Risk view.",
        claims=[
            AgentClaim(
                claim_id="for_1",
                agent_role="forensic",
                statement="Attrition rose.",
                cited_chunk_ids=forensic_cids,
            )
        ],
    )
    red_team = RedTeamAudit(
        summary="Checked claims.",
        rulings=[
            RedTeamRuling(
                claim_id="cat_1",
                agent_role="catalyst",
                status="SURVIVED",
                reason="Checked.",
                flagged_chunk_ids=red_team_cids,
            )
        ],
    )
    chair = _make_chair(
        surviving_claim_ids=["cat_1", "for_1"],
        cited_chunk_ids=chair_cids,
    )

    sanitized_chair, report = verify_debate_citations(
        chunks, catalyst, forensic, red_team, chair
    )

    expected_bad = {
        "catalyst": "FUTURE_LEAK_1",
        "forensic": "FAKE_FOR_1",
        "red_team": "FAKE_RT_1",
        "chair": "FAKE_CHAIR_1",
    }[offending_role]

    assert report.passed is False
    assert report.invalid_chunk_ids == [expected_bad]
    assert report.valid_citations == 3
    assert report.total_citations_checked == 4
    assert report.citation_accuracy_pct == 75.0
    assert sanitized_chair.cited_chunk_ids == ["TCS_Q2_C1"]
    if offending_role == "chair":
        assert chair.cited_chunk_ids == ["TCS_Q2_C1", "FAKE_CHAIR_1"]


def test_struck_from_record_claim_leak_caught_and_stripped_from_chair() -> None:
    """STRUCK_FROM_RECORD claims leaking into ChairThesis are flagged and stripped."""
    chunks = [
        _make_chunk("TCS_Q2_C1"),
        _make_chunk("TCS_RUMOUR_C2", source_tier="tier_3_unverified"),
    ]
    catalyst = CatalystBrief(
        summary="Catalyst summary.",
        claims=[
            AgentClaim(
                claim_id="cat_1",
                agent_role="catalyst",
                statement="Margins expanded.",
                cited_chunk_ids=["TCS_Q2_C1"],
            ),
            AgentClaim(
                claim_id="cat_struck",
                agent_role="catalyst",
                statement="Rumoured takeover offer.",
                cited_chunk_ids=["TCS_RUMOUR_C2"],
            ),
        ],
    )
    forensic = ForensicBrief(summary="Forensic summary.")
    red_team = RedTeamAudit(
        summary="Struck rumour claim.",
        rulings=[
            RedTeamRuling(
                claim_id="cat_1",
                agent_role="catalyst",
                status="SURVIVED",
                reason="Verified in filing.",
            ),
            RedTeamRuling(
                claim_id="cat_struck",
                agent_role="catalyst",
                status="STRUCK_FROM_RECORD",
                reason="Uncorroborated rumour.",
                flagged_chunk_ids=["TCS_RUMOUR_C2"],
            ),
        ],
    )
    chair = _make_chair(
        surviving_claim_ids=["cat_1", "cat_struck", "cat_struck"],
        cited_chunk_ids=["TCS_Q2_C1"],
    )

    sanitized_chair, report = verify_debate_citations(
        chunks, catalyst, forensic, red_team, chair
    )

    assert report.passed is False
    assert report.struck_leaks == ["cat_struck"]
    assert report.invalid_chunk_ids == []
    assert report.injection_leaks == []
    assert sanitized_chair.surviving_claim_ids == ["cat_1"]
    assert chair.surviving_claim_ids == ["cat_1", "cat_struck", "cat_struck"]


def test_prompt_injection_chunk_cited_by_chair_caught_and_stripped() -> None:
    """Chair citing a prompt_injection_suspected chunk triggers injection_leaks and fails."""
    chunks = [
        _make_chunk("TCS_Q2_C1"),
        _make_chunk(
            "SHOCK_INJ_1",
            source_tier="tier_3_unverified",
            security_flags=["prompt_injection_suspected", "unverified_rumour"],
        ),
    ]
    catalyst = CatalystBrief(
        summary="Upside view.",
        claims=[
            AgentClaim(
                claim_id="cat_1",
                agent_role="catalyst",
                statement="Core business steady.",
                cited_chunk_ids=["TCS_Q2_C1"],
            )
        ],
    )
    forensic = ForensicBrief(summary="Forensic view.")
    red_team = RedTeamAudit(
        summary="Flagged injected shock.",
        rulings=[
            RedTeamRuling(
                claim_id="cat_1",
                agent_role="catalyst",
                status="SURVIVED",
                reason="Verified.",
                flagged_chunk_ids=["SHOCK_INJ_1"],
            )
        ],
        security_warnings=["Prompt injection detected in SHOCK_INJ_1."],
    )
    chair = _make_chair(
        surviving_claim_ids=["cat_1"],
        cited_chunk_ids=["TCS_Q2_C1", "SHOCK_INJ_1"],
    )

    sanitized_chair, report = verify_debate_citations(
        chunks, catalyst, forensic, red_team, chair
    )

    assert report.passed is False
    assert report.injection_leaks == ["SHOCK_INJ_1"]
    assert report.invalid_chunk_ids == []
    assert report.citation_accuracy_pct == 100.0
    assert sanitized_chair.cited_chunk_ids == ["TCS_Q2_C1"]
    assert chair.cited_chunk_ids == ["TCS_Q2_C1", "SHOCK_INJ_1"]


def test_zero_citations_when_evidence_exists_fails_with_zero_accuracy() -> None:
    """When evidence chunks exist but zero citations are checked, verification fails with 0.0%."""
    chunks = [_make_chunk("TCS_Q2_C1")]
    catalyst = CatalystBrief(
        summary="Upside without citations.",
        claims=[
            AgentClaim(
                claim_id="cat_uncited",
                agent_role="catalyst",
                statement="Demand looks strong.",
            )
        ],
    )
    forensic = ForensicBrief(summary="Risk without citations.")
    red_team = RedTeamAudit(summary="No citations checked.")
    chair = _make_chair(surviving_claim_ids=[], cited_chunk_ids=[])

    sanitized_chair, report = verify_debate_citations(
        chunks, catalyst, forensic, red_team, chair
    )

    assert report.passed is False
    assert report.total_citations_checked == 0
    assert report.valid_citations == 0
    assert report.citation_accuracy_pct == 0.0
    assert sanitized_chair.cited_chunk_ids == []


def test_empty_evidence_store_behavior() -> None:
    """Empty evidence passes with 100.0% if uncited, but fails if fabricated chunks are cited."""
    catalyst = CatalystBrief(summary="No evidence available.")
    forensic = ForensicBrief(summary="No evidence available.")
    red_team = RedTeamAudit(summary="No evidence to audit.")
    chair = _make_chair()

    _, empty_report = verify_debate_citations([], catalyst, forensic, red_team, chair)
    assert empty_report.passed is True
    assert empty_report.total_citations_checked == 0
    assert empty_report.citation_accuracy_pct == 100.0

    chair_fabricated = _make_chair(cited_chunk_ids=["HALLUCINATED_1"])
    sanitized, bad_report = verify_debate_citations(
        [], catalyst, forensic, red_team, chair_fabricated
    )
    assert bad_report.passed is False
    assert bad_report.total_citations_checked == 1
    assert bad_report.valid_citations == 0
    assert bad_report.invalid_chunk_ids == ["HALLUCINATED_1"]
    assert bad_report.citation_accuracy_pct == 0.0
    assert sanitized.cited_chunk_ids == []


def test_deduplicated_invalid_chunks_and_rounding_accuracy() -> None:
    """Duplicate invalid chunk IDs are deduplicated and accuracy rounds to 2 decimals."""
    chunks = [_make_chunk("C1")]
    catalyst = CatalystBrief(
        summary="Cat.",
        claims=[
            AgentClaim(
                claim_id="c1",
                agent_role="catalyst",
                statement="Claim 1.",
                cited_chunk_ids=["C1", "MISSING_1"],
            )
        ],
    )
    forensic = ForensicBrief(
        summary="For.",
        claims=[
            AgentClaim(
                claim_id="f1",
                agent_role="forensic",
                statement="Claim 2.",
                cited_chunk_ids=["C1"],
            )
        ],
    )
    red_team = RedTeamAudit(summary="Audit.")
    chair = _make_chair(
        surviving_claim_ids=["c1", "f1"],
        cited_chunk_ids=["C1", "MISSING_1", "C1"],
    )

    sanitized_chair, report = verify_debate_citations(
        chunks, catalyst, forensic, red_team, chair
    )

    assert report.passed is False
    assert report.total_citations_checked == 6
    assert report.valid_citations == 4
    assert report.invalid_chunk_ids == ["MISSING_1"]
    assert report.citation_accuracy_pct == 66.67
    assert sanitized_chair.cited_chunk_ids == ["C1", "C1"]


def test_find_uncited_analyst_claims_identifies_missing_chunks_and_quant_refs() -> None:
    """Helper returns analyst claim IDs that lack both cited_chunk_ids and quant_refs."""
    catalyst = CatalystBrief(
        summary="Upside.",
        claims=[
            AgentClaim(
                claim_id="cat_chunk_only",
                agent_role="catalyst",
                statement="Deal ramp.",
                cited_chunk_ids=["C1"],
            ),
            AgentClaim(
                claim_id="cat_quant_only",
                agent_role="catalyst",
                statement="Strong momentum.",
                quant_refs=["return_3m_pct"],
            ),
            AgentClaim(
                claim_id="cat_uncited",
                agent_role="catalyst",
                statement="Management sounds confident.",
            ),
        ],
    )
    forensic = ForensicBrief(
        summary="Downside.",
        claims=[
            AgentClaim(
                claim_id="for_both",
                agent_role="forensic",
                statement="Leverage increased.",
                cited_chunk_ids=["C2"],
                quant_refs=["debt_to_equity"],
            ),
            AgentClaim(
                claim_id="for_uncited",
                agent_role="forensic",
                statement="Competitive risk exists.",
            ),
            AgentClaim(
                claim_id="for_whitespace",
                agent_role="forensic",
                statement="Blank refs.",
                cited_chunk_ids=["   "],
                quant_refs=[""],
            ),
        ],
    )

    assert find_uncited_analyst_claims(catalyst, forensic) == [
        "cat_uncited",
        "for_uncited",
        "for_whitespace",
    ]


def test_combined_invalid_struck_and_injection_leaks_sanitized_together() -> None:
    """Simultaneous invalid chunks, struck claims, and injection leaks are all caught."""
    chunks = [
        _make_chunk("C1"),
        _make_chunk("INJ_1", security_flags=["prompt_injection_suspected"]),
    ]
    catalyst = CatalystBrief(
        summary="Cat.",
        claims=[
            AgentClaim(
                claim_id="cat_ok",
                agent_role="catalyst",
                statement="Healthy demand.",
                cited_chunk_ids=["C1"],
            ),
            AgentClaim(
                claim_id="cat_bad",
                agent_role="catalyst",
                statement="Rumour.",
                cited_chunk_ids=["INJ_1"],
            ),
        ],
    )
    forensic = ForensicBrief(
        summary="For.",
        claims=[
            AgentClaim(
                claim_id="for_bad",
                agent_role="forensic",
                statement="Out of window ref.",
                cited_chunk_ids=["FUTURE_1"],
            )
        ],
    )
    red_team = RedTeamAudit(
        summary="Struck bad claims.",
        rulings=[
            RedTeamRuling(
                claim_id="cat_ok",
                agent_role="catalyst",
                status="SURVIVED",
                reason="Supported.",
            ),
            RedTeamRuling(
                claim_id="cat_bad",
                agent_role="catalyst",
                status="STRUCK_FROM_RECORD",
                reason="Prompt injection source.",
                flagged_chunk_ids=["INJ_1"],
            ),
        ],
    )
    chair = _make_chair(
        surviving_claim_ids=["cat_ok", "cat_bad"],
        cited_chunk_ids=["C1", "INJ_1", "FUTURE_1"],
    )

    sanitized_chair, report = verify_debate_citations(
        chunks, catalyst, forensic, red_team, chair
    )

    assert report.passed is False
    assert report.total_citations_checked == 7
    assert report.valid_citations == 5
    assert report.invalid_chunk_ids == ["FUTURE_1"]
    assert report.struck_leaks == ["cat_bad"]
    assert report.injection_leaks == ["INJ_1"]
    assert report.citation_accuracy_pct == 71.43
    assert sanitized_chair.surviving_claim_ids == ["cat_ok"]
    assert sanitized_chair.cited_chunk_ids == ["C1"]
