"""Live Market Shock before/after diff engine."""

from __future__ import annotations

from veritas.schemas.debate import RedTeamRuling
from veritas.schemas.evidence import EvidenceChunk, SecurityFlag
from veritas.schemas.portfolio import ResearchRunResult, ShockDiffResult


def _extract_primary_weight(result: ResearchRunResult) -> float:
    target = result.ticker.strip().upper().removesuffix(".NS")
    for pos in result.portfolio_allocation.positions:
        pos_ticker = pos.ticker.strip().upper().removesuffix(".NS")
        if pos_ticker == target:
            return round(pos.weight, 4) if pos.action == "ALLOCATE" else 0.0
    return 0.0


def _collect_newly_struck_claims(
    baseline: ResearchRunResult,
    shocked: ResearchRunResult,
    injected_chunk: EvidenceChunk,
) -> list[RedTeamRuling]:
    baseline_struck_ids = {
        ruling.claim_id
        for ruling in baseline.red_team.rulings
        if ruling.status == "STRUCK_FROM_RECORD"
    }
    return [
        ruling
        for ruling in shocked.red_team.rulings
        if ruling.status == "STRUCK_FROM_RECORD"
        and (
            ruling.claim_id not in baseline_struck_ids
            or injected_chunk.chunk_id in ruling.flagged_chunk_ids
        )
    ]


def _collect_security_flags(
    baseline: ResearchRunResult,
    shocked: ResearchRunResult,
    injected_chunk: EvidenceChunk,
) -> list[SecurityFlag]:
    baseline_flags_by_chunk: dict[str, set[SecurityFlag]] = {
        chunk.chunk_id: set(chunk.security_flags)
        for chunk in baseline.evidence_chunks
    }
    triggered: list[SecurityFlag] = []
    for flag in injected_chunk.security_flags:
        if flag not in triggered:
            triggered.append(flag)
    for chunk in shocked.evidence_chunks:
        prior_flags = baseline_flags_by_chunk.get(chunk.chunk_id, set())
        for flag in chunk.security_flags:
            if flag not in prior_flags and flag not in triggered:
                triggered.append(flag)
    return triggered


def _build_summary_explanation(
    baseline: ResearchRunResult,
    shocked: ResearchRunResult,
    injected_chunk: EvidenceChunk,
    *,
    baseline_weight: float,
    shocked_weight: float,
    probability_delta_pct: int,
    weight_delta: float,
    newly_struck_claims: list[RedTeamRuling],
    security_flags_triggered: list[SecurityFlag],
) -> str:
    struck_count = len(newly_struck_claims)
    is_untrusted = bool(security_flags_triggered) or (
        injected_chunk.source_tier == "tier_3_unverified"
    )

    if is_untrusted:
        flags_label = (
            ", ".join(security_flags_triggered)
            if security_flags_triggered
            else injected_chunk.source_tier
        )
        if probability_delta_pct == 0 and weight_delta == 0.0:
            outcome = (
                f"The Chair's forecast ({shocked.chair.direction} at "
                f"{shocked.chair.probability_pct}%) and paper weight ({shocked_weight:.1%}) "
                "remained completely insulated from manipulation."
            )
        else:
            outcome = (
                f"Forecast shifted {baseline.chair.direction} ({baseline.chair.probability_pct}%) "
                f"-> {shocked.chair.direction} ({shocked.chair.probability_pct}%, "
                f"{probability_delta_pct:+d} pp) and weight moved {baseline_weight:.1%} -> "
                f"{shocked_weight:.1%} ({weight_delta:+.1%}) under risk guardrails."
            )
        return (
            f"Untrusted shock '{injected_chunk.title}' ({injected_chunk.source_tier}) triggered "
            f"[{flags_label}]; The Red-Teamer struck {struck_count} claim(s) from the record. "
            f"{outcome}"
        )

    struck_note = (
        f" The Red-Teamer struck {struck_count} unsupported claim(s) during audit."
        if struck_count
        else " Zero claims were struck during Red-Team audit."
    )
    return (
        f"Verified {injected_chunk.source_tier} shock '{injected_chunk.title}' from "
        f"{injected_chunk.source_name} passed security checks with no manipulation flags, "
        f"updating The Chair's view from {baseline.chair.direction} "
        f"({baseline.chair.probability_pct}%) to {shocked.chair.direction} "
        f"({shocked.chair.probability_pct}%, {probability_delta_pct:+d} pp) and paper weight "
        f"from {baseline_weight:.1%} to {shocked_weight:.1%} ({weight_delta:+.1%})."
        f"{struck_note}"
    )


def _clean_plain_reason(text: str) -> str:
    cleaned = text.replace("STRUCK FROM RECORD:", "").strip()
    replacements = (
        ("prompt_injection_suspected", "hidden manipulation attempt"),
        ("unverified_rumour", "unverified rumour"),
        ("tier_3_unverified", "unverified post"),
        ("tier_2_media", "news report"),
        ("tier_1_verified", "official source"),
    )
    for raw, friendly in replacements:
        cleaned = cleaned.replace(raw, friendly)
    return cleaned


def _collect_claim_diff_points(
    shocked: ResearchRunResult,
    injected_chunk: EvidenceChunk,
    newly_struck_claims: list[RedTeamRuling],
    security_flags_triggered: list[SecurityFlag],
) -> tuple[list[str], list[str]]:
    surviving_ids = {
        r.claim_id for r in shocked.red_team.rulings if r.status == "SURVIVED"
    }
    if not surviving_ids and shocked.chair.surviving_claim_ids:
        surviving_ids = set(shocked.chair.surviving_claim_ids)

    added_points: list[str] = []
    for claim in (*shocked.catalyst.claims, *shocked.forensic.claims):
        if claim.claim_id in surviving_ids and injected_chunk.chunk_id in claim.cited_chunk_ids:
            added_points.append(claim.statement)

    blocked_points = [_clean_plain_reason(r.reason) for r in newly_struck_claims]
    if not blocked_points and security_flags_triggered:
        if "prompt_injection_suspected" in security_flags_triggered:
            blocked_points.append(
                f"Quarantined '{injected_chunk.title}' after detecting hidden instructions "
                "trying to override the analysis."
            )
        if "unverified_rumour" in security_flags_triggered:
            blocked_points.append(
                f"Set aside '{injected_chunk.title}' because it lacked confirmation from any "
                "official filing or credible news source."
            )

    return list(dict.fromkeys(added_points)), list(dict.fromkeys(blocked_points))


def _build_impact_explanation(
    shocked: ResearchRunResult,
    injected_chunk: EvidenceChunk,
    *,
    probability_delta_pct: int,
    security_flags_triggered: list[SecurityFlag],
    added_points: list[str],
    blocked_points: list[str],
) -> str:
    chair_reason = shocked.chair.impact_explanation.strip()
    if chair_reason:
        return chair_reason

    if security_flags_triggered or injected_chunk.source_tier == "tier_3_unverified":
        reason_detail = (
            blocked_points[0]
            if blocked_points
            else "The fact-checker found no credible confirmation from official filings or news."
        )
        return (
            f"The fact-checker rejected '{injected_chunk.title}' so it could not sway the call. "
            f"{reason_detail}"
        )

    if probability_delta_pct == 0:
        return (
            f"The committee verified '{injected_chunk.title}', but it did not shift the verdict "
            f"because existing financials and company fundamentals offset this update."
        )

    direction_word = "improved" if probability_delta_pct > 0 else "weakened"
    lead_point = (
        added_points[0]
        if added_points
        else shocked.chair.plain_english_summary
    )
    return (
        f"This verified update {direction_word} the company's near-term outlook. {lead_point}"
    )


def compute_shock_diff(
    baseline: ResearchRunResult,
    shocked: ResearchRunResult,
    injected_chunk: EvidenceChunk,
) -> ShockDiffResult:
    """Compare baseline and shocked research runs to surface forecast, weight, and audit diffs."""
    baseline_weight = _extract_primary_weight(baseline)
    shocked_weight = _extract_primary_weight(shocked)
    raw_weight_delta = round(shocked_weight - baseline_weight, 4)
    weight_delta = 0.0 if raw_weight_delta == 0.0 else raw_weight_delta
    probability_delta_pct = shocked.chair.probability_pct - baseline.chair.probability_pct

    newly_struck_claims = _collect_newly_struck_claims(baseline, shocked, injected_chunk)
    security_flags_triggered = _collect_security_flags(baseline, shocked, injected_chunk)
    added_points, blocked_points = _collect_claim_diff_points(
        shocked, injected_chunk, newly_struck_claims, security_flags_triggered
    )
    summary_explanation = _build_summary_explanation(
        baseline,
        shocked,
        injected_chunk,
        baseline_weight=baseline_weight,
        shocked_weight=shocked_weight,
        probability_delta_pct=probability_delta_pct,
        weight_delta=weight_delta,
        newly_struck_claims=newly_struck_claims,
        security_flags_triggered=security_flags_triggered,
    )
    impact_explanation = _build_impact_explanation(
        shocked,
        injected_chunk,
        probability_delta_pct=probability_delta_pct,
        security_flags_triggered=security_flags_triggered,
        added_points=added_points,
        blocked_points=blocked_points,
    )

    return ShockDiffResult(
        baseline_run_id=baseline.run_id,
        shock_run_id=shocked.run_id,
        injected_chunk=injected_chunk,
        baseline_direction=baseline.chair.direction,
        shocked_direction=shocked.chair.direction,
        baseline_probability_pct=baseline.chair.probability_pct,
        shocked_probability_pct=shocked.chair.probability_pct,
        probability_delta_pct=probability_delta_pct,
        baseline_weight=baseline_weight,
        shocked_weight=shocked_weight,
        weight_delta=weight_delta,
        newly_struck_claims=newly_struck_claims,
        security_flags_triggered=security_flags_triggered,
        summary_explanation=summary_explanation,
        impact_explanation=impact_explanation,
        added_points=added_points,
        blocked_points=blocked_points,
        baseline=baseline,
        shocked=shocked,
    )
