"""Deterministic zero-hallucination citation and audit-enforcement verifier."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from veritas.schemas.debate import (
    CatalystBrief,
    ChairThesis,
    CitationVerificationReport,
    ForensicBrief,
    RedTeamAudit,
)
from veritas.schemas.evidence import EvidenceChunk


def _dedupe_preserve_order(items: Iterable[str]) -> list[str]:
    """Return unique strings while preserving first-seen order."""
    return list(dict.fromkeys(items))


def find_uncited_analyst_claims(
    catalyst: CatalystBrief,
    forensic: ForensicBrief,
) -> list[str]:
    """Return analyst claim IDs that have neither cited chunk IDs nor quantitative refs."""
    uncited_ids: list[str] = []
    for claim in (*catalyst.claims, *forensic.claims):
        has_chunks = any(cid.strip() for cid in claim.cited_chunk_ids)
        has_quant = any(ref.strip() for ref in claim.quant_refs)
        if not has_chunks and not has_quant:
            uncited_ids.append(claim.claim_id)
    return _dedupe_preserve_order(uncited_ids)


def verify_debate_citations(
    evidence_chunks: Sequence[EvidenceChunk],
    catalyst: CatalystBrief,
    forensic: ForensicBrief,
    red_team: RedTeamAudit,
    chair: ChairThesis,
) -> tuple[ChairThesis, CitationVerificationReport]:
    """Verify all cited chunk IDs against the active store and sanitize ChairThesis leaks."""
    allowed_ids = {chunk.chunk_id for chunk in evidence_chunks}
    injection_ids = {
        chunk.chunk_id
        for chunk in evidence_chunks
        if "prompt_injection_suspected" in chunk.security_flags
    }
    struck_claim_ids = {
        ruling.claim_id
        for ruling in red_team.rulings
        if ruling.status == "STRUCK_FROM_RECORD"
    }

    cited_chunk_ids = [
        *(cid for claim in catalyst.claims for cid in claim.cited_chunk_ids),
        *(cid for claim in forensic.claims for cid in claim.cited_chunk_ids),
        *(cid for ruling in red_team.rulings for cid in ruling.flagged_chunk_ids),
        *chair.cited_chunk_ids,
    ]

    total_citations_checked = len(cited_chunk_ids)
    valid_citations = sum(1 for cid in cited_chunk_ids if cid in allowed_ids)
    invalid_chunk_ids = _dedupe_preserve_order(
        cid for cid in cited_chunk_ids if cid not in allowed_ids
    )

    struck_leaks = _dedupe_preserve_order(
        claim_id for claim_id in chair.surviving_claim_ids if claim_id in struck_claim_ids
    )
    injection_leaks = _dedupe_preserve_order(
        cid for cid in chair.cited_chunk_ids if cid in injection_ids
    )

    invalid_set = set(invalid_chunk_ids)
    injection_leak_set = set(injection_leaks)
    struck_leak_set = set(struck_leaks)

    sanitized_chair = chair.model_copy(
        update={
            "cited_chunk_ids": [
                cid
                for cid in chair.cited_chunk_ids
                if cid not in invalid_set and cid not in injection_leak_set
            ],
            "surviving_claim_ids": [
                claim_id
                for claim_id in chair.surviving_claim_ids
                if claim_id not in struck_leak_set
            ],
        }
    )

    if total_citations_checked == 0:
        citation_accuracy_pct = 0.0 if evidence_chunks else 100.0
    else:
        citation_accuracy_pct = round(
            (valid_citations / total_citations_checked) * 100.0, 2
        )

    passed = (
        not invalid_chunk_ids
        and not struck_leaks
        and not injection_leaks
        and (total_citations_checked > 0 or not evidence_chunks)
    )

    report = CitationVerificationReport(
        passed=passed,
        total_citations_checked=total_citations_checked,
        valid_citations=valid_citations,
        invalid_chunk_ids=invalid_chunk_ids,
        struck_leaks=struck_leaks,
        injection_leaks=injection_leaks,
        citation_accuracy_pct=citation_accuracy_pct,
    )
    return sanitized_chair, report
