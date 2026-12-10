"""Deterministic risk-bounded paper portfolio allocator and NO_TRADE gate."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from pydantic import BaseModel

from veritas.config import Settings, get_settings
from veritas.portfolio.stress_test import attach_stress_tests
from veritas.schemas.debate import (
    ChairThesis,
    CitationVerificationReport,
    RedTeamAudit,
)
from veritas.schemas.evidence import EvidenceChunk
from veritas.schemas.market import QuantSnapshot
from veritas.schemas.portfolio import PaperAllocation, PaperPosition, PositionAction

MIN_CONVICTION_BASELINE = 50
MIN_CITATION_ACCURACY_PCT = 80.0
MIN_POSITION_WEIGHT = 0.02
VOLATILITY_TARGET = 20.0
VOLATILITY_FLOOR = 12.0
DEFAULT_VOLATILITY_FALLBACK = 25.0


class PortfolioCandidate(BaseModel):
    """Single-ticker research output evaluated for paper portfolio allocation."""

    quant: QuantSnapshot
    evidence_chunks: list[EvidenceChunk]
    red_team: RedTeamAudit
    chair: ChairThesis
    citation_report: CitationVerificationReport


def _resolve_settings(settings: Settings | None) -> Settings:
    """Return explicit Settings or fall back to cached application defaults."""
    return settings if settings is not None else get_settings()


def _is_clean_primary_or_media_chunk(chunk: EvidenceChunk) -> bool:
    """Return True when a chunk is tier_1_verified or tier_2_media with no security flags."""
    return (
        chunk.source_tier in ("tier_1_verified", "tier_2_media")
        and not chunk.security_flags
    )


def evaluate_no_trade_reasons(
    quant: QuantSnapshot,
    evidence_chunks: Sequence[EvidenceChunk],
    red_team: RedTeamAudit,
    chair: ChairThesis,
    citation_report: CitationVerificationReport,
    settings: Settings | None = None,
    current_drawdown_pct: float = 0.0,
) -> list[str]:
    """Run deterministic NO_TRADE gates over quant, audit, citation, and evidence inputs."""
    resolved = _resolve_settings(settings)
    reasons: list[str] = []

    if current_drawdown_pct >= resolved.max_drawdown_circuit_breaker:
        reasons.append(
            f"Drawdown circuit breaker triggered ({current_drawdown_pct:.1%} >= "
            f"{resolved.max_drawdown_circuit_breaker:.1%})."
        )

    if chair.direction in ("NO_TRADE", "NEUTRAL", "UNDERPERFORM"):
        reasons.append(
            f"Chair direction is {chair.direction} (long-only equity desk requires OUTPERFORM)."
        )

    if chair.probability_pct < resolved.min_conviction_for_trade:
        reasons.append(
            f"Conviction {chair.probability_pct}% is below minimum trade threshold "
            f"({resolved.min_conviction_for_trade}%)."
        )

    citation_failed = (
        not citation_report.passed
        or bool(citation_report.struck_leaks)
        or bool(citation_report.injection_leaks)
        or citation_report.citation_accuracy_pct < MIN_CITATION_ACCURACY_PCT
    )
    if citation_failed:
        reasons.append(
            "Citation or audit integrity verification failed "
            f"(passed={citation_report.passed}, "
            f"accuracy={citation_report.citation_accuracy_pct:.1f}%, "
            f"struck_leaks={len(citation_report.struck_leaks)}, "
            f"injection_leaks={len(citation_report.injection_leaks)})."
        )

    analyst_claims_existed = bool(red_team.rulings) or bool(red_team.rejected_claim_ids)
    survived_count = sum(1 for ruling in red_team.rulings if ruling.status == "SURVIVED")
    if analyst_claims_existed and survived_count == 0:
        reasons.append("All analyst claims were struck or heavily contested by The Red-Teamer.")

    if chair.cited_chunk_ids:
        chunk_by_id = {chunk.chunk_id: chunk for chunk in evidence_chunks}
        has_clean_t1_or_t2 = any(
            cid in chunk_by_id and _is_clean_primary_or_media_chunk(chunk_by_id[cid])
            for cid in chair.cited_chunk_ids
        )
        if not has_clean_t1_or_t2:
            reasons.append(
                f"{quant.ticker} thesis cites zero clean tier_1_verified or tier_2_media "
                "evidence (uncorroborated or tier_3_unverified only)."
            )

    return reasons


def compute_position_weight(
    quant: QuantSnapshot,
    chair: ChairThesis,
    settings: Settings | None = None,
    current_drawdown_pct: float = 0.0,
) -> float:
    """Compute inverse-volatility, conviction-scaled, drawdown-damped position weight."""
    resolved = _resolve_settings(settings)
    if chair.probability_pct <= MIN_CONVICTION_BASELINE:
        return 0.0

    # Smooth conviction ramp: 55% starts at 25% of single-stock cap (~5% of 20% cap),
    # 56% -> 30% (~6%), scaling smoothly up to full cap at 70%+.
    if chair.probability_pct >= 55:
        edge = min(1.0, 0.25 + 0.75 * ((chair.probability_pct - 55) / 15.0))
    else:
        edge = 0.05 + 0.20 * ((chair.probability_pct - MIN_CONVICTION_BASELINE) / 5.0)

    vol = quant.price_metrics.annualized_volatility_30d or DEFAULT_VOLATILITY_FALLBACK
    vol_damper = min(1.0, VOLATILITY_TARGET / max(vol, VOLATILITY_FLOOR))
    dd_damper = (
        0.5
        if current_drawdown_pct >= 0.5 * resolved.max_drawdown_circuit_breaker
        else 1.0
    )

    raw_weight = resolved.max_single_position_weight * edge * vol_damper * dd_damper
    min_bound = min(MIN_POSITION_WEIGHT, resolved.max_single_position_weight)
    clamped = max(min_bound, min(resolved.max_single_position_weight, raw_weight))
    return round(clamped, 4)


def _scale_weights_to_cap(weights: list[float], indices: list[int], cap: float) -> None:
    """Proportionally scale positive weights at ``indices`` so their rounded sum <= ``cap``."""
    group_sum = sum(weights[i] for i in indices)
    if group_sum <= cap + 1e-12 or group_sum <= 0.0:
        return

    scale = cap / group_sum
    for i in indices:
        weights[i] = round(weights[i] * scale, 4)

    # Guard against 4-decimal rounding pushing the group sum marginally above cap.
    cap_rounded = round(cap, 4)
    while round(sum(weights[i] for i in indices), 4) > cap_rounded:
        positive = [i for i in indices if weights[i] > 0.0]
        if not positive:
            break
        target_idx = max(positive, key=lambda idx: weights[idx])
        weights[target_idx] = round(weights[target_idx] - 0.0001, 4)


def _build_allocate_rationale(
    candidate: PortfolioCandidate,
    weight: float,
    settings: Settings,
    current_drawdown_pct: float,
) -> str:
    """Build concise deterministic rationale for an ALLOCATE paper position."""
    vol = candidate.quant.price_metrics.annualized_volatility_30d or DEFAULT_VOLATILITY_FALLBACK
    dd_note = (
        " (50% drawdown damper active)"
        if current_drawdown_pct >= 0.5 * settings.max_drawdown_circuit_breaker
        else ""
    )
    return (
        f"{candidate.chair.direction} at {candidate.chair.probability_pct}% conviction; "
        f"30d vol {vol:.1f}%{dd_note}; weight {weight:.2%} within "
        f"{settings.max_single_position_weight:.0%} single-stock / "
        f"{settings.max_sector_weight:.0%} sector caps."
    )


def _build_paper_allocation(
    items: Sequence[tuple[PortfolioCandidate, PositionAction, float, str]],
    no_trade_reasons: list[str],
    settings: Settings,
) -> PaperAllocation:
    """Assemble PaperAllocation with exact INR rounding and non-negative cash invariant."""
    capital_inr = settings.paper_capital_inr
    weights = [round(weight, 4) for _, _, weight, _ in items]
    alloc_inrs = [
        round(capital_inr * weight, 2) if action == "ALLOCATE" and weight > 0.0 else 0.0
        for (_, action, _, _), weight in zip(items, weights, strict=True)
    ]

    # Guard against cumulative 2-decimal rounding overflow causing negative cash_inr.
    total_alloc_inr = round(sum(alloc_inrs), 2)
    if total_alloc_inr > capital_inr:
        excess = round(total_alloc_inr - capital_inr, 2)
        positive_indices = [i for i, val in enumerate(alloc_inrs) if val >= excess]
        if positive_indices:
            largest_idx = max(positive_indices, key=lambda idx: alloc_inrs[idx])
            alloc_inrs[largest_idx] = round(alloc_inrs[largest_idx] - excess, 2)

    positions: list[PaperPosition] = []
    for (candidate, action, _, rationale), weight, alloc_inr in zip(
        items, weights, alloc_inrs, strict=True
    ):
        positions.append(
            PaperPosition(
                ticker=candidate.quant.ticker,
                sector=candidate.quant.sector,
                action=action,
                weight=weight,
                allocation_inr=alloc_inr,
                rationale=rationale,
            )
        )

    total_weight = round(sum(weights), 4)
    cash_weight = round(max(0.0, 1.0 - total_weight), 4)
    cash_inr = round(max(0.0, capital_inr - round(sum(alloc_inrs), 2)), 2)

    allocation = PaperAllocation(
        capital_inr=capital_inr,
        positions=positions,
        cash_weight=cash_weight,
        cash_inr=cash_inr,
        no_trade_reasons=no_trade_reasons,
        max_single_position_cap=settings.max_single_position_weight,
        max_sector_cap=settings.max_sector_weight,
        max_drawdown_limit=settings.max_drawdown_circuit_breaker,
    )
    quant_by_ticker = {
        candidate.quant.ticker: candidate.quant for candidate, _, _, _ in items
    }
    return attach_stress_tests(allocation, quant_by_ticker)


def allocate_single_position(
    candidate: PortfolioCandidate,
    *,
    settings: Settings | None = None,
    current_drawdown_pct: float = 0.0,
) -> PaperAllocation:
    """Evaluate NO_TRADE gates and compute bounded paper allocation for one ticker."""
    resolved = _resolve_settings(settings)
    reasons = evaluate_no_trade_reasons(
        quant=candidate.quant,
        evidence_chunks=candidate.evidence_chunks,
        red_team=candidate.red_team,
        chair=candidate.chair,
        citation_report=candidate.citation_report,
        settings=resolved,
        current_drawdown_pct=current_drawdown_pct,
    )

    if reasons:
        item = (candidate, "NO_TRADE", 0.0, "; ".join(reasons))
        return _build_paper_allocation([item], reasons, resolved)

    weight = compute_position_weight(
        quant=candidate.quant,
        chair=candidate.chair,
        settings=resolved,
        current_drawdown_pct=current_drawdown_pct,
    )
    if weight <= 0.0:
        fallback_reason = "Zero conviction edge after deterministic sizing."
        item = (candidate, "NO_TRADE", 0.0, fallback_reason)
        return _build_paper_allocation([item], [fallback_reason], resolved)

    rationale = _build_allocate_rationale(candidate, weight, resolved, current_drawdown_pct)
    item = (candidate, "ALLOCATE", weight, rationale)
    return _build_paper_allocation([item], [], resolved)


def rebalance_portfolio(
    candidates: Sequence[PortfolioCandidate],
    *,
    settings: Settings | None = None,
    current_drawdown_pct: float = 0.0,
) -> PaperAllocation:
    """Allocate across multiple candidates enforcing single-stock, sector, and 100% caps."""
    resolved = _resolve_settings(settings)
    if not candidates:
        return _build_paper_allocation([], [], resolved)

    actions: list[PositionAction] = []
    weights: list[float] = []
    rationales: list[str] = []
    portfolio_no_trade_reasons: list[str] = []

    for candidate in candidates:
        reasons = evaluate_no_trade_reasons(
            quant=candidate.quant,
            evidence_chunks=candidate.evidence_chunks,
            red_team=candidate.red_team,
            chair=candidate.chair,
            citation_report=candidate.citation_report,
            settings=resolved,
            current_drawdown_pct=current_drawdown_pct,
        )
        if reasons:
            actions.append("NO_TRADE")
            weights.append(0.0)
            rationales.append("; ".join(reasons))
            for reason in reasons:
                portfolio_no_trade_reasons.append(f"{candidate.quant.ticker}: {reason}")
            continue

        raw_weight = compute_position_weight(
            quant=candidate.quant,
            chair=candidate.chair,
            settings=resolved,
            current_drawdown_pct=current_drawdown_pct,
        )
        if raw_weight <= 0.0:
            reason = "Zero conviction edge after deterministic sizing."
            actions.append("NO_TRADE")
            weights.append(0.0)
            rationales.append(reason)
            portfolio_no_trade_reasons.append(f"{candidate.quant.ticker}: {reason}")
            continue

        actions.append("ALLOCATE")
        weights.append(min(raw_weight, resolved.max_single_position_weight))
        rationales.append("")

    # Enforce per-ticker cap (handles duplicate tickers cleanly if provided).
    ticker_indices: dict[str, list[int]] = defaultdict(list)
    for idx, candidate in enumerate(candidates):
        if actions[idx] == "ALLOCATE":
            ticker_indices[candidate.quant.ticker].append(idx)
    for indices in ticker_indices.values():
        _scale_weights_to_cap(weights, indices, resolved.max_single_position_weight)

    # Enforce per-sector cap (default 35%).
    sector_indices: dict[str, list[int]] = defaultdict(list)
    for idx, candidate in enumerate(candidates):
        if actions[idx] == "ALLOCATE":
            sector_indices[candidate.quant.sector].append(idx)
    for indices in sector_indices.values():
        _scale_weights_to_cap(weights, indices, resolved.max_sector_weight)

    # Enforce total portfolio weight <= 1.0.
    active_indices = [idx for idx, action in enumerate(actions) if action == "ALLOCATE"]
    _scale_weights_to_cap(weights, active_indices, 1.0)

    items: list[tuple[PortfolioCandidate, PositionAction, float, str]] = []
    for idx, candidate in enumerate(candidates):
        if actions[idx] == "ALLOCATE":
            rationale = _build_allocate_rationale(
                candidate, weights[idx], resolved, current_drawdown_pct
            )
        else:
            rationale = rationales[idx]
        items.append((candidate, actions[idx], weights[idx], rationale))

    return _build_paper_allocation(items, portfolio_no_trade_reasons, resolved)
