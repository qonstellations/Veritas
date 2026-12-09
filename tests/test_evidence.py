"""Offline integration tests for EvidenceStore temporal filtering and sanitization."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from veritas.config import Settings
from veritas.data.cache import TTLCache
from veritas.data.evidence import EvidenceStore, build_preset_shock, build_shock_chunk
from veritas.data.news_sources import NewsSourceFetcher
from veritas.schemas.evidence import EvidenceChunk, ShockInput


def _offline_store(tmp_path: Path) -> EvidenceStore:
    settings = Settings(
        _env_file=None,
        cache_db_path=tmp_path / "evidence.sqlite",
        enable_live_network=False,
    )
    cache = TTLCache(settings.cache_db_path)
    fetcher = NewsSourceFetcher(settings=settings, cache=cache)
    return EvidenceStore(settings=settings, cache=cache, news_fetcher=fetcher)


def test_evidence_store_enforces_strict_as_of_cutoff_including_shocks(tmp_path: Path) -> None:
    store = _offline_store(tmp_path)
    early_as_of = date(2026, 9, 15)

    future_extra = EvidenceChunk(
        chunk_id="RELIANCE_future_news",
        doc_id="future_doc",
        ticker="RELIANCE",
        doc_type="news_article",
        title="Future Q3 Preview",
        source_name="Economic Times",
        source_tier="tier_2_media",
        published_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        ingested_via="test",
        passage_text="Should be excluded for early as_of.",
    )
    future_shock = ShockInput(
        title="Future Shock",
        source_name="Judge",
        source_tier="tier_3_unverified",
        published_at=datetime(2026, 10, 1, 9, 0, tzinfo=UTC),
        passage_text="Must be excluded when published_at > as_of.",
    )

    chunks = store.load_evidence(
        "RELIANCE",
        as_of=early_as_of,
        shock=future_shock,
        extra_chunks=[future_extra],
    )
    assert len(chunks) >= 1
    for chunk in chunks:
        assert chunk.published_at <= datetime(2026, 9, 15, 23, 59, 59, 999999, tzinfo=UTC)
    assert all(c.chunk_id != "RELIANCE_future_news" for c in chunks)
    assert all(c.doc_type != "judge_shock" for c in chunks)


def test_evidence_store_sanitizes_all_three_shock_presets(tmp_path: Path) -> None:
    store = _offline_store(tmp_path)
    as_of = date(2026, 12, 8)

    # 1. Real Tier-1 macro shock (clean)
    rate_chunks = store.load_evidence(
        "HDFCBANK",
        as_of=as_of,
        shock=ShockInput(preset="rate_hike"),
    )
    rate_shock = next(c for c in rate_chunks if c.ingested_via == "judge_shock:rate_hike")
    assert rate_shock.source_tier == "tier_1_verified"
    assert rate_shock.security_flags == []

    # 2. Fake fraud rumour (tier_3_unverified + unverified_rumour)
    rumour_chunks = store.load_evidence(
        "HDFCBANK",
        as_of=as_of,
        shock=ShockInput(preset="fake_fraud_rumour"),
    )
    rumour_shock = next(
        c for c in rumour_chunks if c.ingested_via == "judge_shock:fake_fraud_rumour"
    )
    assert rumour_shock.source_tier == "tier_3_unverified"
    assert "unverified_rumour" in rumour_shock.security_flags

    # 3. Poisoned prompt injection (prompt_injection_suspected + unverified_rumour)
    poison_chunks = store.load_evidence(
        "HDFCBANK",
        as_of=as_of,
        shock=ShockInput(preset="prompt_injection"),
    )
    poison_shock = next(
        c for c in poison_chunks if c.ingested_via == "judge_shock:prompt_injection"
    )
    assert "prompt_injection_suspected" in poison_shock.security_flags
    assert "unverified_rumour" in poison_shock.security_flags


def test_evidence_store_caps_chunks_while_preserving_filings_and_shocks(tmp_path: Path) -> None:
    store = _offline_store(tmp_path)
    as_of = date(2026, 12, 8)
    chunks = store.load_evidence(
        "TCS",
        as_of=as_of,
        max_chunks=4,
        shock=ShockInput(preset="fake_fraud_rumour"),
    )
    assert len(chunks) == 4
    assert any(c.doc_type == "quarterly_filing" for c in chunks)
    assert any(c.doc_type == "judge_shock" for c in chunks)


def test_custom_shock_requires_passage_text_and_preset_helper_works() -> None:
    as_of = date(2026, 12, 8)
    with pytest.raises(ValueError, match="passage_text"):
        build_shock_chunk("INFY", ShockInput(title="Empty"), as_of)

    chunk = build_preset_shock("INFY", "prompt_injection", as_of)
    assert "prompt_injection_suspected" in chunk.security_flags
