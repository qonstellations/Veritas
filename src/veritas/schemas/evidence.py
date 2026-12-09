"""EvidenceChunk and live Market Shock input schemas."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

SourceTier = Literal["tier_1_verified", "tier_2_media", "tier_3_unverified"]
SecurityFlag = Literal["prompt_injection_suspected", "unverified_rumour"]
DocType = Literal[
    "quarterly_filing",
    "corporate_action",
    "news_article",
    "macro_release",
    "judge_shock",
]
ShockPreset = Literal["rate_hike", "fake_fraud_rumour", "prompt_injection"]


def normalize_utc_datetime(value: datetime) -> datetime:
    """Ensure datetimes are timezone-aware UTC for strict <= as_of comparisons."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class EvidenceChunk(BaseModel):
    """Unified passage-level evidence unit with provenance and security flags."""

    chunk_id: str = Field(min_length=1)
    doc_id: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    doc_type: DocType
    title: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    source_tier: SourceTier
    url: str | None = None
    published_at: datetime
    ingested_via: str = Field(min_length=1)
    passage_text: str = Field(min_length=1)
    security_flags: list[SecurityFlag] = Field(default_factory=list)

    @field_validator("published_at")
    @classmethod
    def _ensure_utc(cls, value: datetime) -> datetime:
        return normalize_utc_datetime(value)


class ShockInput(BaseModel):
    """Judge-supplied live Market Shock preset or custom payload."""

    preset: ShockPreset | None = None
    title: str | None = None
    source_name: str | None = None
    source_tier: SourceTier = "tier_3_unverified"
    url: str | None = None
    published_at: datetime | None = None
    passage_text: str | None = None

    @field_validator("published_at")
    @classmethod
    def _ensure_optional_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return normalize_utc_datetime(value)
