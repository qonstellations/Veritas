"""4-role adversarial debate orchestrator with deterministic Red-Team guardrails."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel

from veritas.agents.llm import GroqLLMClient, LLMClient, LLMResponse
from veritas.agents.prompts import (
    CATALYST_SYSTEM_PROMPT,
    CHAIR_SYSTEM_PROMPT,
    DEFAULT_RETAIL_GLOSSARY,
    FORENSIC_SYSTEM_PROMPT,
    MANDATORY_DISCLOSURES,
    RED_TEAM_SYSTEM_PROMPT,
    build_catalyst_user_prompt,
    build_chair_user_prompt,
    build_forensic_user_prompt,
    build_red_team_user_prompt,
)
from veritas.agents.verifier import verify_debate_citations
from veritas.config import Settings, get_settings
from veritas.data.evidence import select_key_evidence_chunks
from veritas.schemas.debate import (
    AgentClaim,
    CatalystBrief,
    ChairThesis,
    CitationVerificationReport,
    ForensicBrief,
    RedTeamAudit,
    RedTeamRuling,
    RetailTermGlossaryItem,
    RunTelemetry,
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


def _ensure_chair_guardrails(
    chair: ChairThesis,
    surviving_claims: Sequence[AgentClaim],
    horizon_weeks: int,
) -> ChairThesis:
    """Guarantee mandatory retail disclosures, plain glossary items, and horizon alignment."""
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

    return chair.model_copy(
        update={
            "horizon_weeks": horizon_weeks,
            "surviving_claim_ids": surviving_ids,
            "glossary": merged_glossary,
            "disclosures": disclosures,
        }
    )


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

    def run(
        self,
        quant_snapshot: QuantSnapshot,
        evidence_chunks: Sequence[EvidenceChunk],
        *,
        horizon_weeks: int = 4,
    ) -> DebateRunOutput:
        """Execute the full 4-persona adversarial pipeline and citation audit."""
        sanitized_chunks = sanitize_evidence_chunks(evidence_chunks)
        focused_chunks = select_key_evidence_chunks(
            sanitized_chunks,
            ticker=quant_snapshot.ticker,
            limit=30,
        )
        responses: list[LLMResponse] = []

        catalyst_raw, cat_resp = self.llm_client.complete_json(
            role="catalyst",
            system_prompt=CATALYST_SYSTEM_PROMPT,
            user_prompt=build_catalyst_user_prompt(quant_snapshot, focused_chunks),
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
            or c.ingested_via.startswith("judge_shock:")
        ]
        if not chair_chunks:
            chair_chunks = select_key_evidence_chunks(
                safe_chunks,
                ticker=quant_snapshot.ticker,
                limit=15,
            )

        chair_raw, chair_resp = self.llm_client.complete_json(
            role="chair",
            system_prompt=CHAIR_SYSTEM_PROMPT,
            user_prompt=build_chair_user_prompt(
                quant_snapshot,
                surviving_claims,
                red_team,
                chair_chunks,
                horizon_weeks=horizon_weeks,
            ),
            response_model=ChairThesis,
        )
        responses.append(chair_resp)

        guarded_chair = _ensure_chair_guardrails(chair_raw, surviving_claims, horizon_weeks)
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
        )
