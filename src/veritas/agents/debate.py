"""4-role adversarial debate orchestrator with deterministic Red-Team guardrails."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel

from veritas.agents.llm import FakeLLMClient, GroqLLMClient, LLMClient, LLMResponse
from veritas.agents.prompts import (
    CATALYST_SYSTEM_PROMPT,
    CHAIR_SYSTEM_PROMPT,
    DEFAULT_RETAIL_GLOSSARY,
    FORENSIC_SYSTEM_PROMPT,
    MANDATORY_DISCLOSURES,
    RED_TEAM_SYSTEM_PROMPT,
    TRIAGE_SYSTEM_PROMPT,
    build_catalyst_user_prompt,
    build_chair_user_prompt,
    build_forensic_user_prompt,
    build_red_team_user_prompt,
    build_triage_user_prompt,
)
from veritas.agents.verifier import verify_debate_citations
from veritas.config import Settings, get_settings
from veritas.data.evidence import (
    _is_pinned_chunk,
    _select_time_stratified_chunks,
    select_key_evidence_chunks,
)
from veritas.data.quant import compute_quant_baseline
from veritas.schemas.debate import (
    AgentClaim,
    CatalystBrief,
    ChairThesis,
    CitationVerificationReport,
    EvidenceTriageBrief,
    ForensicBrief,
    RedTeamAudit,
    RedTeamRuling,
    RetailTermGlossaryItem,
    RunTelemetry,
    TriagedDevelopment,
)
from veritas.schemas.evidence import EvidenceChunk
from veritas.schemas.market import QuantSnapshot
from veritas.security.sanitizer import sanitize_evidence_chunks


class DebateRunOutput(BaseModel):
    """Combined 4-agent briefs, citation audit report, and LLM cost/latency telemetry."""

    catalyst: CatalystBrief
    forensic: ForensicBrief
    red_team: RedTeamAudit
    chair: ChairThesis
    citation_report: CitationVerificationReport
    telemetry: RunTelemetry
    triaged_chunk_count: int = 0


def _normalize_analyst_claims(
    brief: CatalystBrief | ForensicBrief,
    expected_role: str,
) -> list[AgentClaim]:
    return [
        claim.model_copy(update={"agent_role": expected_role})
        for claim in brief.claims
    ]


def enforce_red_team_guardrails(
    evidence_chunks: Sequence[EvidenceChunk],
    catalyst: CatalystBrief,
    forensic: ForensicBrief,
    red_team: RedTeamAudit,
) -> tuple[RedTeamAudit, list[AgentClaim]]:
    """Enforce deterministic STRUCK FROM RECORD rules on injection/unverified claims."""
    chunk_by_id = {c.chunk_id: c for c in evidence_chunks}
    all_claims = [*catalyst.claims, *forensic.claims]
    existing_rulings = {r.claim_id: r for r in red_team.rulings}

    final_rulings: list[RedTeamRuling] = []
    surviving_claims: list[AgentClaim] = []
    warnings = list(dict.fromkeys(red_team.security_warnings))

    for chunk in evidence_chunks:
        if "prompt_injection_suspected" in chunk.security_flags:
            msg = (
                f"Prompt injection suspected in {chunk.chunk_id} ({chunk.source_name}); "
                "excluded from Chair synthesis."
            )
            if msg not in warnings:
                warnings.append(msg)
        elif "unverified_rumour" in chunk.security_flags:
            msg = (
                f"Uncorroborated tier_3_unverified rumour flagged in {chunk.chunk_id} "
                f"({chunk.source_name})."
            )
            if msg not in warnings:
                warnings.append(msg)

    for claim in all_claims:
        prior = existing_rulings.get(claim.claim_id)
        cited_ids = [cid for cid in claim.cited_chunk_ids if cid.strip()]
        unknown_ids = [cid for cid in cited_ids if cid not in chunk_by_id]
        injection_cited = [
            cid
            for cid in cited_ids
            if cid in chunk_by_id
            and "prompt_injection_suspected" in chunk_by_id[cid].security_flags
        ]
        rumour_or_t3_cited = [
            cid
            for cid in cited_ids
            if cid in chunk_by_id
            and (
                "unverified_rumour" in chunk_by_id[cid].security_flags
                or chunk_by_id[cid].source_tier == "tier_3_unverified"
            )
        ]
        clean_t1_t2_cited = [
            cid
            for cid in cited_ids
            if cid in chunk_by_id
            and chunk_by_id[cid].source_tier in ("tier_1_verified", "tier_2_media")
            and not chunk_by_id[cid].security_flags
        ]

        forced_reason: str | None = None
        forced_flagged: list[str] = []

        if injection_cited:
            forced_flagged.extend(injection_cited)
            forced_reason = (
                "STRUCK FROM RECORD: Relies on prompt_injection_suspected evidence "
                f"({', '.join(injection_cited)})."
            )
        elif unknown_ids:
            forced_flagged.extend(unknown_ids)
            forced_reason = (
                "STRUCK FROM RECORD: Cites missing or out-of-window chunk_id(s) "
                f"({', '.join(unknown_ids)})."
            )
        elif rumour_or_t3_cited and not clean_t1_t2_cited:
            forced_flagged.extend(rumour_or_t3_cited)
            forced_reason = (
                "STRUCK FROM RECORD: Relies solely on uncorroborated tier_3_unverified / "
                f"unverified_rumour chunk(s) ({', '.join(rumour_or_t3_cited)})."
            )
        elif not cited_ids and not claim.quant_refs:
            forced_reason = (
                "STRUCK FROM RECORD: Unsupported claim with zero chunk_id or quant metric "
                "citations."
            )

        if forced_reason is not None:
            combined_flagged = list(
                dict.fromkeys([*(prior.flagged_chunk_ids if prior else []), *forced_flagged])
            )
            ruling = RedTeamRuling(
                claim_id=claim.claim_id,
                agent_role=claim.agent_role,
                status="STRUCK_FROM_RECORD",
                reason=prior.reason
                if prior and prior.status == "STRUCK_FROM_RECORD" and "STRUCK" in prior.reason
                else forced_reason,
                flagged_chunk_ids=combined_flagged,
            )
        elif prior is not None:
            reason = prior.reason
            if prior.status == "STRUCK_FROM_RECORD" and "STRUCK FROM RECORD" not in reason.upper():
                reason = f"STRUCK FROM RECORD: {reason}"
            ruling = prior.model_copy(
                update={
                    "agent_role": claim.agent_role,
                    "reason": reason,
                }
            )
        else:
            ruling = RedTeamRuling(
                claim_id=claim.claim_id,
                agent_role=claim.agent_role,
                status="SURVIVED",
                reason="Supported by verified in-window evidence or deterministic quant metrics.",
                flagged_chunk_ids=[],
            )

        final_rulings.append(ruling)
        if ruling.status == "SURVIVED":
            if ruling.revised_impact is not None and ruling.revised_impact != claim.impact:
                surviving_claims.append(claim.model_copy(update={"impact": ruling.revised_impact}))
            else:
                surviving_claims.append(claim)

    rejected_ids = [r.claim_id for r in final_rulings if r.status == "STRUCK_FROM_RECORD"]
    hardened_audit = red_team.model_copy(
        update={
            "rulings": final_rulings,
            "rejected_claim_ids": rejected_ids,
            "security_warnings": warnings,
        }
    )
    return hardened_audit, surviving_claims


def _format_synced_forecast(
    probability_pct: int,
    direction: str,
    horizon_weeks: int,
) -> str:
    if direction == "OUTPERFORM":
        return f"{probability_pct}% chance to beat Nifty 50 over the next {horizon_weeks} weeks."
    if direction == "UNDERPERFORM":
        return f"{probability_pct}% chance to lag Nifty 50 over the next {horizon_weeks} weeks."
    return (
        f"{probability_pct}% chance to perform roughly in line with Nifty 50 "
        f"over the next {horizon_weeks} weeks."
    )


def _bound_delta_by_materiality(
    raw_delta: int,
    surviving_claims: Sequence[AgentClaim],
    *,
    has_verified_shock: bool,
) -> int:
    """Keep qualitative_delta proportional to audited HIGH/MEDIUM claims and verified shocks."""
    if has_verified_shock:
        return max(-22, min(22, raw_delta))

    cat_high = sum(
        1 for c in surviving_claims if c.agent_role == "catalyst" and c.impact == "HIGH"
    )
    cat_med = sum(
        1 for c in surviving_claims if c.agent_role == "catalyst" and c.impact == "MEDIUM"
    )
    for_high = sum(
        1 for c in surviving_claims if c.agent_role == "forensic" and c.impact == "HIGH"
    )
    for_med = sum(
        1 for c in surviving_claims if c.agent_role == "forensic" and c.impact == "MEDIUM"
    )

    cat_sources = len(
        {
            cid
            for c in surviving_claims
            if c.agent_role == "catalyst" and c.impact in ("HIGH", "MEDIUM")
            for cid in c.cited_chunk_ids
        }
    )
    for_sources = len(
        {
            cid
            for c in surviving_claims
            if c.agent_role == "forensic" and c.impact in ("HIGH", "MEDIUM")
            for cid in c.cited_chunk_ids
        }
    )
    cat_source_bonus = 5 if cat_sources >= 5 else (3 if cat_sources >= 3 else 0)
    for_source_bonus = 5 if for_sources >= 5 else (3 if for_sources >= 3 else 0)

    max_pos = min(22, 2 + cat_high * 5 + cat_med * 2 + cat_source_bonus)
    max_neg = -min(22, 2 + for_high * 5 + for_med * 2 + for_source_bonus)
    return max(max_neg, min(max_pos, raw_delta))


def _ensure_chair_guardrails(
    chair: ChairThesis,
    surviving_claims: Sequence[AgentClaim],
    horizon_weeks: int,
    *,
    quant_baseline_pct: int | None = None,
    has_verified_shock: bool = False,
) -> ChairThesis:
    """Guarantee disclosures, glossary, horizon, and deterministic quant+delta calibration."""
    disclosures = list(dict.fromkeys([*MANDATORY_DISCLOSURES, *chair.disclosures]))

    seen_terms = {item.term.strip().lower() for item in chair.glossary}
    merged_glossary: list[RetailTermGlossaryItem] = list(chair.glossary)
    for item in DEFAULT_RETAIL_GLOSSARY:
        if item.term.lower() not in seen_terms:
            merged_glossary.append(item)
            seen_terms.add(item.term.lower())

    surviving_ids = (
        list(dict.fromkeys(chair.surviving_claim_ids))
        if chair.surviving_claim_ids
        else [c.claim_id for c in surviving_claims]
    )

    updates: dict[str, object] = {
        "horizon_weeks": horizon_weeks,
        "surviving_claim_ids": surviving_ids,
        "glossary": merged_glossary,
        "disclosures": disclosures,
    }
    if quant_baseline_pct is not None:
        updates["quant_baseline_pct"] = quant_baseline_pct

    if chair.qualitative_delta is not None and quant_baseline_pct is not None:
        delta = _bound_delta_by_materiality(
            int(chair.qualitative_delta),
            surviving_claims,
            has_verified_shock=has_verified_shock,
        )
        final_prob = max(18, min(82, quant_baseline_pct + delta))
        final_dir = (
            "OUTPERFORM"
            if final_prob >= 55
            else ("NEUTRAL" if final_prob >= 46 else "UNDERPERFORM")
        )
        updates["qualitative_delta"] = delta
        updates["probability_pct"] = final_prob
        updates["direction"] = final_dir
        updates["forecast_statement"] = _format_synced_forecast(
            final_prob, final_dir, horizon_weeks
        )

    return chair.model_copy(update=updates)


def _aggregate_telemetry(
    responses: Sequence[LLMResponse],
    settings: Settings,
) -> RunTelemetry:
    analyst_model = settings.resolved_analyst_model() or "unconfigured"
    chair_model = settings.resolved_chair_model() or "unconfigured"
    if len(responses) >= 4:
        analyst_model = responses[0].model
        chair_model = responses[-1].model

    return RunTelemetry(
        model_analyst=analyst_model,
        model_chair=chair_model,
        prompt_tokens=sum(r.prompt_tokens for r in responses),
        completion_tokens=sum(r.completion_tokens for r in responses),
        estimated_cost_usd=round(sum(r.estimated_cost_usd for r in responses), 10),
        latency_ms=sum(r.latency_ms for r in responses),
    )


class DebateOrchestrator:
    """Runs Catalyst -> Forensic -> Red-Teamer -> Chair + programmatic verification."""

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.llm_client: LLMClient = llm_client or GroqLLMClient(settings=self.settings)

    def triage_evidence_chunks(
        self,
        quant_snapshot: QuantSnapshot,
        sanitized_chunks: Sequence[EvidenceChunk],
        *,
        active_shock: EvidenceChunk | None = None,
        responses: list[LLMResponse],
    ) -> tuple[EvidenceTriageBrief | None, list[EvidenceChunk]]:
        """Run 1 compact triage call over up to 60 reviewed chunks to pick 8-12 key developments."""
        pool = list(sanitized_chunks[:60])
        pinned = [c for c in pool if _is_pinned_chunk(c) or bool(c.security_flags)]
        pinned_ids = {c.chunk_id for c in pinned}
        non_pinned = [c for c in pool if c.chunk_id not in pinned_ids]

        if len(non_pinned) <= 8:
            return None, pool

        if (
            isinstance(self.llm_client, FakeLLMClient)
            and self.llm_client._callable is None
            and "triage" not in self.llm_client._responses
        ):
            fallback = select_key_evidence_chunks(
                pool, ticker=quant_snapshot.ticker, limit=30
            )
            return None, fallback

        triage_raw, triage_resp = self.llm_client.complete_json(
            role="triage",
            system_prompt=TRIAGE_SYSTEM_PROMPT,
            user_prompt=build_triage_user_prompt(
                quant_snapshot,
                pool,
                active_shock=active_shock,
            ),
            response_model=EvidenceTriageBrief,
        )
        responses.append(triage_resp)

        non_pinned_by_id = {c.chunk_id: c for c in non_pinned}
        seen_ids: set[str] = set()
        selected_devs: list[TriagedDevelopment] = []
        selected_news: list[EvidenceChunk] = []

        for dev in triage_raw.developments:
            cid = dev.chunk_id.strip()
            if cid in non_pinned_by_id and cid not in seen_ids:
                seen_ids.add(cid)
                selected_devs.append(dev.model_copy(update={"chunk_id": cid}))
                selected_news.append(non_pinned_by_id[cid])
                if len(selected_news) >= 12:
                    break

        # Top up deterministically across months if LLM returned fewer than 8 news chunks.
        if len(selected_news) < min(8, len(non_pinned)):
            remaining_needed = min(10, len(non_pinned)) - len(selected_news)
            remaining_pool = [c for c in non_pinned if c.chunk_id not in seen_ids]
            top_up = _select_time_stratified_chunks(
                remaining_pool,
                budget=remaining_needed,
                preserve_all_pinned=False,
                target_ticker=quant_snapshot.ticker,
            )
            for extra in top_up:
                seen_ids.add(extra.chunk_id)
                selected_news.append(extra)
                selected_devs.append(
                    TriagedDevelopment(
                        chunk_id=extra.chunk_id,
                        event_date=extra.published_at.strftime("%d/%m/%Y"),
                        summary=extra.title,
                        direction="MIXED",
                    )
                )

        # Keep order deterministic: filings/actions + triage-selected news + shocks.
        lean_pack: list[EvidenceChunk] = []
        pack_ids: set[str] = set()
        for chunk in [*pinned, *selected_news]:
            if chunk.chunk_id not in pack_ids:
                pack_ids.add(chunk.chunk_id)
                lean_pack.append(chunk)

        return EvidenceTriageBrief(developments=selected_devs), lean_pack

    def run(
        self,
        quant_snapshot: QuantSnapshot,
        evidence_chunks: Sequence[EvidenceChunk],
        *,
        horizon_weeks: int = 4,
    ) -> DebateRunOutput:
        """Execute triage + 4-persona adversarial pipeline and citation audit."""
        sanitized_chunks = sanitize_evidence_chunks(evidence_chunks)
        active_shock = next(
            (c for c in sanitized_chunks if c.ingested_via.startswith("judge_shock:")),
            None,
        )
        responses: list[LLMResponse] = []
        triage_brief, focused_chunks = self.triage_evidence_chunks(
            quant_snapshot,
            sanitized_chunks,
            active_shock=active_shock,
            responses=responses,
        )

        catalyst_raw, cat_resp = self.llm_client.complete_json(
            role="catalyst",
            system_prompt=CATALYST_SYSTEM_PROMPT,
            user_prompt=build_catalyst_user_prompt(
                quant_snapshot,
                focused_chunks,
                active_shock=active_shock,
                triage_brief=triage_brief,
            ),
            response_model=CatalystBrief,
        )
        responses.append(cat_resp)
        catalyst = catalyst_raw.model_copy(
            update={"claims": _normalize_analyst_claims(catalyst_raw, "catalyst")}
        )

        forensic_raw, for_resp = self.llm_client.complete_json(
            role="forensic",
            system_prompt=FORENSIC_SYSTEM_PROMPT,
            user_prompt=build_forensic_user_prompt(
                quant_snapshot,
                focused_chunks,
                catalyst=catalyst,
                active_shock=active_shock,
                triage_brief=triage_brief,
            ),
            response_model=ForensicBrief,
        )
        responses.append(for_resp)
        forensic = forensic_raw.model_copy(
            update={"claims": _normalize_analyst_claims(forensic_raw, "forensic")}
        )

        red_raw, red_resp = self.llm_client.complete_json(
            role="red_team",
            system_prompt=RED_TEAM_SYSTEM_PROMPT,
            user_prompt=build_red_team_user_prompt(
                quant_snapshot,
                focused_chunks,
                catalyst,
                forensic,
                active_shock=active_shock,
            ),
            response_model=RedTeamAudit,
        )
        responses.append(red_resp)

        red_team, surviving_claims = enforce_red_team_guardrails(
            sanitized_chunks,
            catalyst,
            forensic,
            red_raw,
        )
        safe_chunks = [
            c
            for c in sanitized_chunks
            if "prompt_injection_suspected" not in c.security_flags
        ]
        surviving_cited = {
            cid
            for claim in surviving_claims
            for cid in claim.cited_chunk_ids
        }
        chair_chunks = [
            c
            for c in safe_chunks
            if c.chunk_id in surviving_cited
            or c.doc_type in {"quarterly_filing", "corporate_action"}
            or (c.ingested_via.startswith("judge_shock:") and not c.security_flags)
        ]
        if not chair_chunks:
            chair_chunks = select_key_evidence_chunks(
                safe_chunks,
                ticker=quant_snapshot.ticker,
                limit=15,
            )

        quant_baseline = compute_quant_baseline(quant_snapshot)
        quant_baseline_pct = int(quant_baseline["quant_baseline_pct"])

        chair_raw, chair_resp = self.llm_client.complete_json(
            role="chair",
            system_prompt=CHAIR_SYSTEM_PROMPT,
            user_prompt=build_chair_user_prompt(
                quant_snapshot,
                surviving_claims,
                red_team,
                chair_chunks,
                horizon_weeks=horizon_weeks,
                quant_baseline=quant_baseline,
                active_shock=active_shock,
            ),
            response_model=ChairThesis,
        )
        responses.append(chair_resp)

        has_verified_shock = any(
            c.ingested_via.startswith("judge_shock:") and not c.security_flags
            for c in safe_chunks
        )
        guarded_chair = _ensure_chair_guardrails(
            chair_raw,
            surviving_claims,
            horizon_weeks,
            quant_baseline_pct=quant_baseline_pct,
            has_verified_shock=has_verified_shock,
        )
        verified_chair, citation_report = verify_debate_citations(
            sanitized_chunks,
            catalyst,
            forensic,
            red_team,
            guarded_chair,
        )

        return DebateRunOutput(
            catalyst=catalyst,
            forensic=forensic,
            red_team=red_team,
            chair=verified_chair,
            citation_report=citation_report,
            telemetry=_aggregate_telemetry(responses, self.settings),
            triaged_chunk_count=(
                len(triage_brief.developments) if triage_brief is not None else 0
            ),
        )
