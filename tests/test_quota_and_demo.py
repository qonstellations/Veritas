"""Tests for structured 429 quota responses, research caching, and demo portfolio seeding."""

from __future__ import annotations

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import openai
from fastapi.testclient import TestClient

from veritas.agents.llm import OpenAILLMClient
from veritas.api.app import create_app
from veritas.api.service import VeritasService
from veritas.config import Settings
from veritas.data.cache import TTLCache
from veritas.schemas.debate import (
    AgentClaim,
    CatalystBrief,
    ChairThesis,
    ForensicBrief,
    RedTeamAudit,
    RedTeamRuling,
)
from veritas.schemas.portfolio import DemoPortfolioSnapshot

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from seed_demo_portfolio import seed_demo_portfolio  # noqa: E402


class _CountingFakeLLM:
    def __init__(self) -> None:
        self.calls: int = 0

    def complete_json(self, *, role, system_prompt, user_prompt, response_model, **_kw):
        from veritas.agents.llm import LLMResponse

        self.calls += 1
        resp = LLMResponse(content="{}", model="test-model", latency_ms=5)
        if role == "catalyst":
            return (
                CatalystBrief(
                    summary="Core earnings remain resilient.",
                    claims=[
                        AgentClaim(
                            claim_id="cat_1",
                            agent_role="catalyst",
                            impact="MEDIUM",
                            statement="Steady revenue expansion noted in latest release.",
                            quant_refs=["price_metrics.return_1m_pct"],
                        )
                    ],
                ),
                resp,
            )
        if role == "forensic":
            return (
                ForensicBrief(
                    summary="Moderate valuation multiples.",
                    claims=[
                        AgentClaim(
                            claim_id="for_1",
                            agent_role="forensic",
                            impact="LOW",
                            statement="Routine daily volatility continues.",
                            quant_refs=["price_metrics.annualized_volatility_30d"],
                        )
                    ],
                ),
                resp,
            )
        if role == "red_team":
            return (
                RedTeamAudit(
                    summary="Both claims grounded in metrics.",
                    rulings=[
                        RedTeamRuling(
                            claim_id="cat_1",
                            agent_role="catalyst",
                            status="SURVIVED",
                            revised_impact="MEDIUM",
                            reason="Verified metric.",
                        ),
                        RedTeamRuling(
                            claim_id="for_1",
                            agent_role="forensic",
                            status="SURVIVED",
                            revised_impact="LOW",
                            reason="Routine volatility.",
                        ),
                    ],
                ),
                resp,
            )
        return (
            ChairThesis(
                plain_english_summary="Balanced setup with modest upside.",
                qualitative_delta=2,
                surviving_claim_ids=["cat_1", "for_1"],
                cited_chunk_ids=[],
                invalidation_triggers=["Drop below ₹1,200."],
                disclosures=["Educational research only."],
            ),
            resp,
        )


def _offline_settings(tmp_path: Path, **overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "cache_db_path": tmp_path / "cache.sqlite",
        "enable_live_network": False,
        "llm_base_url": "https://api.example.com/v1",
        "llm_api_key": "test-key",
        "llm_analyst_model": "analyst-model",
        "llm_chair_model": "chair-model",
        "repo_url": "https://github.com/qonstellations/Veritas",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_rate_limit_error(
    message: str, *, retry_after: str | None = None
) -> openai.RateLimitError:
    headers = {"retry-after": retry_after} if retry_after else {}
    req = httpx.Request("POST", "https://api.example.com/v1/chat/completions")
    resp = httpx.Response(429, headers=headers, request=req)
    return openai.RateLimitError(message, response=resp, body={"error": {"message": message}})


def test_structured_429_rate_limit_minute_and_daily_quota_responses(tmp_path: Path) -> None:
    def _build_failing_client(exc: Exception) -> TestClient:
        class _FakeCompletions:
            def create(self, **_kwargs):
                raise exc

        class _FakeSdkClient:
            chat = type("_Chat", (), {"completions": _FakeCompletions()})()
            responses = type("_Resp", (), {"create": lambda *_a, **_k: None})()

        settings = _offline_settings(tmp_path, llm_api_mode="chat_completions")
        llm = OpenAILLMClient(
            settings=settings,
            client=_FakeSdkClient(),
            max_retries=1,
            sleep_fn=lambda _s: None,
        )
        svc = VeritasService(
            settings=settings,
            cache=TTLCache(tmp_path / "c.sqlite"),
            llm_client=llm,
        )
        return TestClient(create_app(service=svc, frontend_dist=tmp_path / "no_dist"))

    # 1. Per-minute 429 -> RATE_LIMIT_MINUTE with Retry-After header & repo_url
    minute_exc = _make_rate_limit_error(
        "Rate limit exceeded: requests per minute (RPM)", retry_after="42"
    )
    minute_client = _build_failing_client(minute_exc)
    res_min = minute_client.post(
        "/api/research/run",
        json={"ticker": "HDFCBANK", "as_of": "2026-12-08"},
    )
    assert res_min.status_code == 429
    assert res_min.headers["retry-after"] == "42"
    body_min = res_min.json()
    assert body_min["error_code"] == "RATE_LIMIT_MINUTE"
    assert body_min["retry_after_seconds"] == 42
    assert body_min["repo_url"] == "https://github.com/qonstellations/Veritas"
    assert "busy right now" in body_min["message"]

    # 2. Daily RESOURCE_EXHAUSTED -> QUOTA_EXHAUSTED_DAILY immediately
    daily_exc = _make_rate_limit_error(
        "RESOURCE_EXHAUSTED: insufficient_quota for daily requests (RPD)"
    )
    daily_client = _build_failing_client(daily_exc)
    res_day = daily_client.post(
        "/api/research/run",
        json={"ticker": "TCS", "as_of": "2026-12-08"},
    )
    assert res_day.status_code == 429
    body_day = res_day.json()
    assert body_day["error_code"] == "QUOTA_EXHAUSTED_DAILY"
    assert body_day["repo_url"] == "https://github.com/qonstellations/Veritas"
    assert "quota" in body_day["message"].lower()

    # 3. Upstream 503 overload during portfolio & research -> structured AI_SERVICE_UNAVAILABLE 503
    req_503 = httpx.Request("POST", "https://api.example.com/v1/chat/completions")
    resp_503 = httpx.Response(503, request=req_503)
    srv_exc = openai.InternalServerError(
        "Error code: 503",
        response=resp_503,
        body={"error": {"message": "Service unavailable"}},
    )
    srv_client = _build_failing_client(srv_exc)
    res_503 = srv_client.post(
        "/api/portfolio/rebalance",
        json={"tickers": ["HDFCBANK"], "as_of": "2026-12-08"},
    )
    assert res_503.status_code == 503
    body_503 = res_503.json()
    assert body_503["error_code"] == "AI_SERVICE_UNAVAILABLE"
    assert body_503["retry_after_seconds"] == 30
    assert body_503["repo_url"] == "https://github.com/qonstellations/Veritas"

    res_run_503 = srv_client.post(
        "/api/research/run",
        json={"ticker": "HDFCBANK", "as_of": "2026-12-08"},
    )
    assert res_run_503.status_code == 503
    assert res_run_503.json()["error_code"] == "AI_SERVICE_UNAVAILABLE"


def test_research_caching_and_demo_portfolio_seeder_hydrates_runs(tmp_path: Path) -> None:
    settings = _offline_settings(tmp_path)
    llm = _CountingFakeLLM()
    svc = VeritasService(
        settings=settings,
        cache=TTLCache(settings.cache_db_path),
        llm_client=llm,
    )

    # First run calls 4 agents; identical (symbol, start_date, as_of) second run costs 0 LLM calls.
    r1 = svc.run_research("HDFCBANK", start_date=date(2026, 11, 8), as_of=date(2026, 12, 8))
    assert llm.calls == 4
    r2 = svc.run_research("HDFCBANK", start_date=date(2026, 11, 8), as_of=date(2026, 12, 8))
    assert llm.calls == 4
    assert r2.run_id == r1.run_id

    # Seed a 2-stock demo snapshot offline and verify GET /api/demo/portfolio + shock hydration.
    snap_path = tmp_path / "demo_snapshot.json"
    seed_llm = _CountingFakeLLM()
    seed_svc = VeritasService(
        settings=settings,
        cache=TTLCache(tmp_path / "seed_cache.sqlite"),
        llm_client=seed_llm,
        demo_snapshot_path=snap_path,
    )
    snap = seed_demo_portfolio(
        tickers=["HDFCBANK", "TCS"],
        as_of=date(2026, 12, 8),
        lookback_days=30,
        delay_seconds=0.0,
        output_path=snap_path,
        service=seed_svc,
    )
    assert snap_path.is_file()
    parsed = DemoPortfolioSnapshot.model_validate(json.loads(snap_path.read_text(encoding="utf-8")))
    assert len(parsed.runs) == 2
    assert len(parsed.allocation.positions) == 2

    # Fresh service pointing at snapshot serves /api/demo/portfolio with 0 baseline calls
    fresh_llm = _CountingFakeLLM()
    fresh_svc = VeritasService(
        settings=settings,
        cache=TTLCache(tmp_path / "fresh_cache.sqlite"),
        llm_client=fresh_llm,
        demo_snapshot_path=snap_path,
    )
    client = TestClient(create_app(service=fresh_svc, frontend_dist=tmp_path / "no_dist"))

    demo_resp = client.get("/api/demo/portfolio")
    assert demo_resp.status_code == 200
    assert len(demo_resp.json()["runs"]) == 2
    assert fresh_llm.calls == 0

    # Immediate repeat research on snapshot stock/window also hits cache (0 LLM calls)
    cached_resp = client.post(
        "/api/research/run",
        json={
            "ticker": "HDFCBANK",
            "start_date": snap.start_date.isoformat(),
            "as_of": snap.as_of.isoformat(),
            "horizon_weeks": 4,
        },
    )
    assert cached_resp.status_code == 200
    assert fresh_llm.calls == 0

    # Health reports demo snapshot available + repo_url
    health_resp = client.get("/api/health")
    assert health_resp.json()["demo_snapshot_available"] is True
    assert health_resp.json()["repo_url"] == "https://github.com/qonstellations/Veritas"
    assert isinstance(parsed.generated_at, datetime) and parsed.generated_at.tzinfo == UTC
