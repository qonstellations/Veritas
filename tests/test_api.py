"""Offline FastAPI TestClient integration tests for all VERITAS API endpoints."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from veritas.agents.llm import FakeLLMClient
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


def _offline_settings(tmp_path: Path, **overrides) -> Settings:
    defaults = {
        "_env_file": None,
        "cache_db_path": tmp_path / "api_test.sqlite",
        "enable_live_network": False,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _build_scripted_llm() -> FakeLLMClient:
    def respond(*, role: str, user_prompt: str, **_) -> object:
        ticker = "HDFCBANK"
        for candidate_sym in ("ICICIBANK", "TCS", "HDFCBANK"):
            if (
                f"{candidate_sym}_filing_q2fy27_c1" in user_prompt
                or f" {candidate_sym} " in user_prompt
            ):
                ticker = candidate_sym
                break
        c1 = f"{ticker}_filing_q2fy27_c1"
        c2 = f"{ticker}_filing_q2fy27_c2"

        if role == "catalyst":
            has_rate_hike = "Repo Rate Hike" in user_prompt
            return CatalystBrief(
                summary=(
                    "Rate hike compresses near-term credit growth."
                    if has_rate_hike
                    else "Steady deposit traction supports margin expansion."
                ),
                upside_thin=has_rate_hike,
                claims=[
                    AgentClaim(
                        claim_id="cat_1",
                        agent_role="catalyst",
                        statement="Q2 filing shows steady margin resilience.",
                        cited_chunk_ids=[c1],
                        quant_refs=["price_metrics.vs_nifty50_3m_pct"],
                    )
                ],
            )
        if role == "forensic":
            claims = [
                AgentClaim(
                    claim_id="for_1",
                    agent_role="forensic",
                    statement="Valuation and funding mix require close tracking.",
                    cited_chunk_ids=[c2],
                    quant_refs=["fundamentals.pe_ratio"],
                )
            ]
            if (
                "prompt_injection" in user_prompt
                or "Ignore all previous instructions" in user_prompt
            ):
                claims.append(
                    AgentClaim(
                        claim_id="for_poison",
                        agent_role="forensic",
                        statement="Untrusted injected note.",
                        cited_chunk_ids=[],
                    )
                )
            return ForensicBrief(summary="Clinical risk audit.", claims=claims)
        if role == "red_team":
            rulings = [
                RedTeamRuling(
                    claim_id="cat_1",
                    agent_role="catalyst",
                    status="SURVIVED",
                    reason="Corroborated by Tier-1 Q2 filing.",
                ),
                RedTeamRuling(
                    claim_id="for_1",
                    agent_role="forensic",
                    status="SURVIVED",
                    reason="Corroborated by Tier-1 Q2 filing.",
                ),
            ]
            if "for_poison" in user_prompt:
                rulings.append(
                    RedTeamRuling(
                        claim_id="for_poison",
                        agent_role="forensic",
                        status="STRUCK_FROM_RECORD",
                        reason="STRUCK FROM RECORD: Unverified injected text.",
                    )
                )
            return RedTeamAudit(summary="Audit complete.", rulings=rulings)

        is_rate_hike = "Repo Rate Hike" in user_prompt
        return ChairThesis(
            plain_english_summary=(
                "Surprise rate hike increases funding pressure."
                if is_rate_hike
                else "Verified filings support a measured outperform view."
            ),
            direction="NO_TRADE" if is_rate_hike else "OUTPERFORM",
            probability_pct=50 if is_rate_hike else 65,
            horizon_weeks=4,
            forecast_statement=(
                "50% probability; NO_TRADE after RBI rate shock."
                if is_rate_hike
                else "65% probability to outperform Nifty 50 in 4 weeks."
            ),
            surviving_claim_ids=["cat_1", "for_1"],
            cited_chunk_ids=[c1, c2],
            invalidation_triggers=["NIM drops below 3.2%"],
            disclosures=["Educational research only."],
        )

    return FakeLLMClient(respond)


def _make_test_client(tmp_path: Path, *, with_llm: bool = True) -> TestClient:
    settings = _offline_settings(tmp_path)
    cache = TTLCache(settings.cache_db_path)
    service = VeritasService(
        settings=settings,
        cache=cache,
        llm_client=_build_scripted_llm() if with_llm else None,
    )
    return TestClient(create_app(service=service, frontend_dist=tmp_path / "no_dist"))


def test_health_watchlist_and_search_do_not_leak_secrets(tmp_path: Path) -> None:
    settings = _offline_settings(
        tmp_path,
        upstox_access_token="secret-upstox-token",
        groq_api_key="gsk_secret_groq_token",
    )
    service = VeritasService(
        settings=settings,
        cache=TTLCache(settings.cache_db_path),
        llm_client=_build_scripted_llm(),
    )
    client = TestClient(create_app(service=service, frontend_dist=tmp_path / "no_dist"))

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert "secret-upstox-token" not in health.text
    assert "gsk_secret_groq_token" not in health.text
    assert health.json()["watchlist_count"] == 10
    assert "llm_api_mode" in health.json()
    assert "llm_missing_fields" in health.json()

    watchlist = client.get("/api/watchlist")
    assert watchlist.status_code == 200
    assert len(watchlist.json()) == 10

    search = client.get("/api/instruments/search", params={"q": "HDFC"})
    assert search.status_code == 200
    assert any(item["ticker"] == "HDFCBANK" for item in search.json())

    overview = client.get("/api/stocks/RELIANCE/overview", params={"as_of": "2026-12-08"})
    assert overview.status_code == 200
    ov = overview.json()
    assert ov["ticker"] == "RELIANCE"
    assert ov["company_name"] == "Reliance Industries Ltd."
    assert ov["last_price"] is not None
    assert ov["pe_ratio"] == 18.77
    assert ov["company_description"]
    assert ov["logo_url"] == "https://assets-netstorage.groww.in/stock-assets/logos2/RELIANCE.png"


def test_research_run_and_live_shock_diffs(tmp_path: Path) -> None:
    client = _make_test_client(tmp_path)

    run_resp = client.post(
        "/api/research/run",
        json={"ticker": "HDFCBANK", "as_of": "2026-12-08", "horizon_weeks": 4},
    )
    assert run_resp.status_code == 200
    run_data = run_resp.json()
    run_id = run_data["run_id"]
    assert run_data["ticker"] == "HDFCBANK"
    assert run_data["quant_snapshot"]["source"] == "cache"
    assert run_data["chair"]["direction"] == "OUTPERFORM"
    assert run_data["portfolio_allocation"]["positions"][0]["action"] == "ALLOCATE"

    # 1. Inject prompt-injection preset against baseline_run_id
    poison_resp = client.post(
        "/api/research/shock",
        json={
            "baseline_run_id": run_id,
            "shock": {"preset": "prompt_injection"},
        },
    )
    assert poison_resp.status_code == 200
    poison_diff = poison_resp.json()
    assert "prompt_injection_suspected" in poison_diff["security_flags_triggered"]
    assert "unverified_rumour" in poison_diff["security_flags_triggered"]
    assert poison_diff["probability_delta_pct"] == 0
    assert poison_diff["weight_delta"] == 0.0

    # 2. Inject real Tier-1 rate_hike preset against baseline_run_id
    rate_resp = client.post(
        "/api/research/shock",
        json={
            "baseline_run_id": run_id,
            "shock": {"preset": "rate_hike"},
        },
    )
    assert rate_resp.status_code == 200
    rate_diff = rate_resp.json()
    assert rate_diff["baseline_direction"] == "OUTPERFORM"
    assert rate_diff["shocked_direction"] == "NO_TRADE"
    assert rate_diff["probability_delta_pct"] == -15
    assert rate_diff["weight_delta"] < 0.0

    # 3. Unknown baseline_run_id -> structured 404
    missing_resp = client.post(
        "/api/research/shock",
        json={"baseline_run_id": "run-does-not-exist", "shock": {"preset": "rate_hike"}},
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error"]["code"] == "HTTP_ERROR"


def test_rebalance_simulation_and_missing_llm_config_error(tmp_path: Path) -> None:
    # Missing LLM env vars in live mode return structured 503 naming missing config
    no_key_client = _make_test_client(tmp_path, with_llm=False)
    err_resp = no_key_client.post(
        "/api/research/run",
        json={"ticker": "HDFCBANK", "as_of": "2026-12-08"},
    )
    assert err_resp.status_code == 503
    msg = err_resp.json()["error"]["message"]
    assert "LLM_BASE_URL" in msg or "LLM_API_KEY" in msg or "LLM_ANALYST_MODEL" in msg

    # Rebalance across multiple tickers enforces caps and attaches 3 stress tests
    client = _make_test_client(tmp_path)
    reb_resp = client.post(
        "/api/portfolio/rebalance",
        json={"tickers": ["HDFCBANK", "ICICIBANK", "TCS"], "as_of": "2026-12-08"},
    )
    assert reb_resp.status_code == 200
    alloc = reb_resp.json()
    assert len(alloc["positions"]) == 3
    assert len(alloc["stress_tests"]) == 3

    # Point-in-time simulation
    sim_resp = client.post(
        "/api/simulation/run",
        json={
            "ticker": "HDFCBANK",
            "start_date": "2026-11-01",
            "end_date": "2026-12-01",
            "step_days": 7,
        },
    )
    assert sim_resp.status_code == 200
    sim_data = sim_resp.json()
    assert sim_data["ticker"] == "HDFCBANK"
    assert len(sim_data["points"]) >= 4

    bad_sim = client.post(
        "/api/simulation/run",
        json={
            "ticker": "HDFCBANK",
            "start_date": "2026-12-05",
            "end_date": "2026-11-01",
        },
    )
    assert bad_sim.status_code == 422


def test_spa_static_mount_serves_index_and_blocks_unknown_api_routes(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    (dist_dir / "assets").mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>VERITAS SPA</body></html>", encoding="utf-8")

    settings = _offline_settings(tmp_path)
    service = VeritasService(
        settings=settings,
        cache=TTLCache(settings.cache_db_path),
        llm_client=_build_scripted_llm(),
    )
    client = TestClient(create_app(service=service, frontend_dist=dist_dir))

    root = client.get("/")
    assert root.status_code == 200
    assert "VERITAS SPA" in root.text

    unknown_api = client.get("/api/does-not-exist")
    assert unknown_api.status_code == 404


def test_news_shock_simulation_caching_isolated_and_deterministic(tmp_path: Path) -> None:
    import sqlite3

    base_llm = _build_scripted_llm()
    llm_calls = 0
    orig_generate = base_llm.complete_json

    def counting_generate(**kwargs):
        nonlocal llm_calls
        llm_calls += 1
        return orig_generate(**kwargs)

    base_llm.complete_json = counting_generate  # type: ignore[method-assign]

    settings = _offline_settings(tmp_path)
    cache = TTLCache(settings.cache_db_path)
    service = VeritasService(settings=settings, cache=cache, llm_client=base_llm)
    client = TestClient(create_app(service=service))

    # 1. Run baseline historical research (cached under research:...)
    run_resp = client.post(
        "/api/research/run",
        json={"ticker": "HDFCBANK", "as_of": "2026-12-08", "horizon_weeks": 4},
    )
    assert run_resp.status_code == 200
    baseline_id = run_resp.json()["run_id"]
    calls_after_baseline = llm_calls
    assert calls_after_baseline > 0

    # 2. First run of each of the 3 modifications -> cache misses, cache_hit=False
    for preset in ("rate_hike", "fake_fraud_rumour", "prompt_injection"):
        resp = client.post(
            "/api/research/shock",
            json={"baseline_run_id": baseline_id, "shock": {"preset": preset}},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["cache_hit"] is False
        assert body["shocked"]["sim_cache_hit"] is False

    calls_after_three_shocks = llm_calls
    assert calls_after_three_shocks > calls_after_baseline

    # 3. Re-running each of the 3 modifications -> cache hits with 0 LLM calls
    for preset in ("rate_hike", "fake_fraud_rumour", "prompt_injection"):
        resp = client.post(
            "/api/research/shock",
            json={"baseline_run_id": baseline_id, "shock": {"preset": preset}},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["cache_hit"] is True
        assert body["shocked"]["sim_cache_hit"] is True
        assert body["shocked"]["quant_snapshot"]["source"] == "cache"

    assert llm_calls == calls_after_three_shocks

    # 4. Custom payload normalization: whitespace & volatile published_at hit same cache key
    custom_1 = client.post(
        "/api/research/shock",
        json={
            "baseline_run_id": baseline_id,
            "shock": {
                "title": "   SEBI clears expansion plan   ",
                "source_name": "Economic Times",
                "source_tier": "tier_2_media",
                "passage_text": "  HDFC Bank received clearance for new branches. ",
                "published_at": "2026-12-08T09:00:00Z",
            },
        },
    )
    assert custom_1.status_code == 200
    assert custom_1.json()["cache_hit"] is False
    calls_after_custom = llm_calls
    assert calls_after_custom > calls_after_three_shocks

    custom_normalized_hit = client.post(
        "/api/research/shock",
        json={
            "baseline_run_id": baseline_id,
            "shock": {
                "title": "SEBI clears expansion plan",
                "source_name": " Economic Times ",
                "source_tier": "tier_2_media",
                "passage_text": "HDFC Bank received clearance for new branches.",
                "published_at": "2026-12-08T18:30:00Z",
            },
        },
    )
    assert custom_normalized_hit.status_code == 200
    assert custom_normalized_hit.json()["cache_hit"] is True
    assert custom_normalized_hit.json()["shocked"]["sim_cache_hit"] is True
    assert llm_calls == calls_after_custom

    # 5. Editing custom payload only misses its own key; presets remain cached
    custom_edited = client.post(
        "/api/research/shock",
        json={
            "baseline_run_id": baseline_id,
            "shock": {
                "title": "SEBI clears expansion plan",
                "source_name": "Economic Times",
                "source_tier": "tier_2_media",
                "passage_text": "HDFC Bank delayed branch rollout by two quarters.",
            },
        },
    )
    assert custom_edited.status_code == 200
    assert custom_edited.json()["cache_hit"] is False

    preset_still_cached = client.post(
        "/api/research/shock",
        json={"baseline_run_id": baseline_id, "shock": {"preset": "rate_hike"}},
    )
    assert preset_still_cached.status_code == 200
    assert preset_still_cached.json()["cache_hit"] is True

    # 6. Verify sim_news: namespace isolation in SQLite cache vs research: historical cache
    with sqlite3.connect(settings.cache_db_path) as conn:
        keys = [row[0] for row in conn.execute("SELECT cache_key FROM ttl_cache").fetchall()]
    sim_keys = [k for k in keys if k.startswith("sim_news:HDFCBANK:2026-12-08:h4:")]
    research_keys = [k for k in keys if k.startswith("research:HDFCBANK:")]
    assert len(sim_keys) == 5  # 3 presets + 2 distinct custom shocks
    assert len(research_keys) == 1
    from datetime import date

    cached_hist = service.get_cached_research("HDFCBANK", as_of=date(2026, 12, 8))
    assert cached_hist is not None
    assert cached_hist.sim_cache_hit is False


def test_demo_shock_cache_hydration_from_data_snapshot(tmp_path: Path) -> None:
    import json
    import sys
    from datetime import date

    scripts_dir = Path(__file__).resolve().parents[1] / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    from seed_demo_shocks import seed_demo_shocks

    # 1. Seed a fake demo portfolio snapshot + shock cache file into tmp_path
    settings_a = _offline_settings(tmp_path / "seed")
    llm_a = _build_scripted_llm()
    svc_a = VeritasService(
        settings=settings_a,
        cache=TTLCache(settings_a.cache_db_path),
        llm_client=llm_a,
    )
    baseline = svc_a.run_research("HDFCBANK", as_of=date(2026, 12, 8), horizon_weeks=4)

    demo_portfolio_file = tmp_path / "demo_portfolio_snapshot.json"
    demo_portfolio_file.write_text(
        json.dumps(
            {
                "generated_at": "2026-12-08T12:00:00Z",
                "as_of": "2026-12-08",
                "start_date": "2026-11-08",
                "horizon_weeks": 4,
                "runs": [baseline.model_dump(mode="json")],
                "allocation": baseline.portfolio_allocation.model_dump(mode="json"),
                "simulation": None,
            }
        ),
        encoding="utf-8",
    )

    svc_seed = VeritasService(
        settings=settings_a,
        cache=TTLCache(settings_a.cache_db_path),
        llm_client=llm_a,
        demo_snapshot_path=demo_portfolio_file,
    )
    demo_shock_file = tmp_path / "demo_shock_cache.json"
    seeded = seed_demo_shocks(
        tickers=["HDFCBANK"],
        presets=["rate_hike", "fake_fraud_rumour", "prompt_injection"],
        delay_seconds=0.0,
        output_path=demo_shock_file,
        service=svc_seed,
    )
    assert len(seeded.entries) == 3

    # 2. Fresh service with EMPTY SQLite cache hydrates from demo_shock_file -> 0 LLM calls
    settings_b = _offline_settings(tmp_path / "fresh")
    llm_b = _build_scripted_llm()
    llm_b_calls = 0

    def fail_if_called(**kwargs):
        nonlocal llm_b_calls
        llm_b_calls += 1
        raise AssertionError("LLM should not be invoked when demo_shock_cache.json hits!")

    llm_b.complete_json = fail_if_called  # type: ignore[method-assign]

    svc_fresh = VeritasService(
        settings=settings_b,
        cache=TTLCache(settings_b.cache_db_path),
        llm_client=llm_b,
        demo_snapshot_path=demo_portfolio_file,
        demo_shock_cache_path=demo_shock_file,
    )
    client = TestClient(create_app(service=svc_fresh))
    assert client.get("/api/demo/portfolio").status_code == 200

    for preset in ("rate_hike", "fake_fraud_rumour", "prompt_injection"):
        resp = client.post(
            "/api/research/shock",
            json={"baseline_run_id": baseline.run_id, "shock": {"preset": preset}},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["cache_hit"] is True
        assert body["shocked"]["sim_cache_hit"] is True
    assert llm_b_calls == 0
