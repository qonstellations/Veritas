"""4-role adversarial debate, citation audit, and telemetry schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

AgentRole = Literal["triage", "catalyst", "forensic", "red_team", "chair"]
AnalystRole = Literal["catalyst", "forensic"]
ClaimStatus = Literal["SURVIVED", "STRUCK_FROM_RECORD"]
ClaimImpact = Literal["HIGH", "MEDIUM", "LOW"]
TriageDirection = Literal["POSITIVE", "NEGATIVE", "MIXED"]
ForecastDirection = Literal["OUTPERFORM", "UNDERPERFORM", "NEUTRAL", "NO_TRADE"]


class TriagedDevelopment(BaseModel):
    """Single material real-world development selected by the evidence triage step."""

    chunk_id: str
    event_date: str = ""
    summary: str
    direction: TriageDirection = "MIXED"


class EvidenceTriageBrief(BaseModel):
    """Structured triage output listing 8 to 12 most material distinct developments."""

    developments: list[TriagedDevelopment] = Field(default_factory=list)


class AgentClaim(BaseModel):
    """Single qualitative claim emitted by The Catalyst or The Forensic."""

    claim_id: str
    agent_role: AnalystRole
    statement: str
    impact: ClaimImpact = "MEDIUM"
    cited_chunk_ids: list[str] = Field(default_factory=list)
    quant_refs: list[str] = Field(default_factory=list)


class CatalystBrief(BaseModel):
    """Structured upside thesis from The Catalyst."""

    summary: str
    upside_thin: bool = False
    claims: list[AgentClaim] = Field(default_factory=list)


class ForensicBrief(BaseModel):
    """Structured risk and forensic accounting critique from The Forensic."""

    summary: str
    claims: list[AgentClaim] = Field(default_factory=list)


class RedTeamRuling(BaseModel):
    """Explicit SURVIVED or STRUCK_FROM_RECORD audit ruling from The Red-Teamer."""

    claim_id: str
    agent_role: AnalystRole
    status: ClaimStatus
    reason: str
    revised_impact: ClaimImpact | None = None
    flagged_chunk_ids: list[str] = Field(default_factory=list)


class RedTeamAudit(BaseModel):
    """Complete cross-examination report produced by The Red-Teamer."""

    summary: str
    rulings: list[RedTeamRuling] = Field(default_factory=list)
    rejected_claim_ids: list[str] = Field(default_factory=list)
    security_warnings: list[str] = Field(default_factory=list)


class RetailTermGlossaryItem(BaseModel):
    """Plain-English explainer tooltip for a financial metric or concept."""

    term: str
    plain_english: str


class ChairThesis(BaseModel):
    """Final retail-facing investment thesis and forecast from The Chair (CIO)."""

    plain_english_summary: str
    direction: ForecastDirection = "NEUTRAL"
    probability_pct: int = Field(default=50, ge=0, le=100)
    qualitative_delta: int | None = Field(default=None, ge=-22, le=22)
    quant_baseline_pct: int | None = Field(default=None, ge=0, le=100)
    horizon_weeks: int = Field(default=4, ge=1, le=52)
    forecast_statement: str = ""
    impact_explanation: str = ""
    surviving_claim_ids: list[str] = Field(default_factory=list)
    cited_chunk_ids: list[str] = Field(default_factory=list)
    invalidation_triggers: list[str] = Field(min_length=1)
    glossary: list[RetailTermGlossaryItem] = Field(default_factory=list)
    disclosures: list[str] = Field(min_length=1)


class CitationVerificationReport(BaseModel):
    """Deterministic zero-hallucination and audit-enforcement verification output."""

    passed: bool
    total_citations_checked: int = Field(ge=0)
    valid_citations: int = Field(ge=0)
    invalid_chunk_ids: list[str] = Field(default_factory=list)
    struck_leaks: list[str] = Field(default_factory=list)
    injection_leaks: list[str] = Field(default_factory=list)
    citation_accuracy_pct: float = Field(ge=0.0, le=100.0)


class RunTelemetry(BaseModel):
    """LLM model, token, cost, and latency tracking per research run."""

    model_analyst: str
    model_chair: str
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    estimated_cost_usd: float = Field(default=0.0, ge=0.0)
    latency_ms: int = Field(default=0, ge=0)
