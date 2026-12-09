"""Offline tests for deterministic stress tests, shock diffs, and PIT simulation."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from veritas.agents.shock import compute_shock_diff
from veritas.config import Settings
from veritas.data.cache import TTLCache
from veritas.data.evidence import EvidenceStore, build_preset_shock
from veritas.data.market_data import MarketDataService
from veritas.data.news_sources import NewsSourceFetcher
from veritas.portfolio.simulator import default_pit_evaluator, run_point_in_time_simulation
from veritas.portfolio.stress_test import attach_stress_tests, run_stress_tests
from veritas.schemas.debate import (
    AgentClaim,
    CatalystBrief,
    ChairThesis,
    CitationVerificationReport,
    ForensicBrief,
    RedTeamAudit,
    RedTeamRuling,
    RunTelemetry,
)
from veritas.schemas.evidence import EvidenceChunk
from veritas.schemas.market import Fundamentals, PriceMetrics, QuantSnapshot
from veritas.schemas.portfolio import PaperAllocation, PaperPosition, ResearchRunResult


def _quant(
    ticker: str,
    sector: str,
    *,
    vol_30d: float | None = 20.0,
    return_1m: float = 3.0,
    vs_nifty: float = 2.5,
) -> QuantSnapshot:
    return QuantSnapshot(
        ticker=ticker,
        instrument_key=f"NSE_EQ|{ticker}",
        sector=sector,
        as_of=date(2026, 11, 20),
        source="cache",
        price_metrics=PriceMetrics(
            last_close=1500.0,
            return_1m_pct=return_1m,
            return_3m_pct=6.0,
            vs_nifty50_3m_pct=vs_nifty,
            annualized_volatility_30d=vol_30d,
            volume_ratio_20d=1.1,
        ),
        fundamentals=Fundamentals(
            pe_ratio=20.0,
            revenue_growth_yoy_pct=12.0,
            net_margin_pct=18.0,
            debt_to_equity=0.4,
            period_ended=date(2026, 9, 30),
        ),
    )


def _allocation(
    positions: list[PaperPosition],
    *,
    capital_inr: float = 1_000_000.0,
    max_drawdown_limit: float = 0.10,
) -> PaperAllocation:
    active_weight = sum(p.weight for p in positions if p.action == "ALLOCATE")
    cash_weight = round(max(0.0, 1.0 - active_weight), 4)
    return PaperAllocation(
        capital_inr=capital_inr,
        positions=positions,
        cash_weight=cash_weight,
        cash_inr=round(capital_inr * cash_weight, 2),
        no_trade_reasons=[],
        max_single_position_cap=0.20,
        max_sector_cap=0.35,
        max_drawdown_limit=max_drawdown_limit,
    )


def _clean_chunk(chunk_id: str = "HDFCBANK_filing_c1", ticker: str = "HDFCBANK") -> EvidenceChunk:
    return EvidenceChunk(
        chunk_id=chunk_id,
        doc_id=f"{ticker.lower()}_q2",
        ticker=ticker,
        doc_type="quarterly_filing",
        title=f"{ticker} Q2 Results",
        source_name="NSE Corporate Filing",
        source_tier="tier_1_verified",
        published_at=datetime(2026, 10, 18, 12, 0, tzinfo=UTC),
        ingested_via="curated_filings",
        passage_text="Strong deposit growth and margin expansion stabilized credit costs.",
    )


def _research_result(
    *,
    run_id: str,
    ticker: str,
    direction: str,
    probability_pct: int,
    weight: float,
    action: str,
    chunks: list[EvidenceChunk],
    rulings: list[RedTeamRuling],
) -> ResearchRunResult:
    quant = _quant(ticker, "Financials")
    pos = PaperPosition(
        ticker=ticker,
        sector="Financials",
        action=action,  # type: ignore[arg-type]
        weight=weight,
        allocation_inr=round(1_000_000.0 * weight, 2),
        rationale="Test position",
    )
    alloc = _allocation([pos])
    return ResearchRunResult(
        run_id=run_id,
        ticker=ticker,
        as_of=date(2026, 11, 20),
        quant_snapshot=quant,
        evidence_chunks=chunks,
        catalyst=CatalystBrief(
            summary="Catalyst summary",
            upside_thin=False,
            claims=[
                AgentClaim(
                    claim_id="cat_1",
                    agent_role="catalyst",
                    statement="Deposit growth supports margins.",
                    cited_chunk_ids=[chunks[0].chunk_id],
                )
            ],
        ),
        forensic=ForensicBrief(
            summary="Forensic summary",
            claims=[
                AgentClaim(
                    claim_id="for_1",
                    agent_role="forensic",
                    statement="Rate sensitivity remains elevated.",
                    cited_chunk_ids=[chunks[0].chunk_id],
                )
            ],
        ),
        red_team=RedTeamAudit(
            summary="Audit complete",
            rulings=rulings,
            rejected_claim_ids=[r.claim_id for r in rulings if r.status == "STRUCK_FROM_RECORD"],
            security_warnings=[],
        ),
        chair=ChairThesis(
            plain_english_summary="Balanced retail summary.",
            direction=direction,  # type: ignore[arg-type]
            probability_pct=probability_pct,
            horizon_weeks=4,
            forecast_statement=f"{direction} ({probability_pct}%)",
            surviving_claim_ids=["cat_1"],
            cited_chunk_ids=[chunks[0].chunk_id],
            invalidation_triggers=["NII contraction below 3.2%"],
            glossary=[],
            disclosures=["Educational research only; not investment advice."],
        ),
        citation_report=CitationVerificationReport(
            passed=True,
            total_citations_checked=2,
            valid_citations=2,
            citation_accuracy_pct=100.0,
        ),
        portfolio_allocation=alloc,
        telemetry=RunTelemetry(
            model_analyst="llama-3.1-8b-instant",
            model_chair="llama-3.3-70b-versatile",
        ),
    )


def test_stress_tests_capped_single_position_passes_drawdown_limit() -> None:
    alloc = _allocation(
        [
            PaperPosition(
                ticker="HDFCBANK",
                sector="Financials",
                action="ALLOCATE",
                weight=0.20,
                allocation_inr=200_000.0,
                rationale="20% capped Financials exposure",
            )
        ]
    )
    quants = {"HDFCBANK": _quant("HDFCBANK", "Financials", vol_30d=24.0)}

    attached = attach_stress_tests(alloc, quants)
    assert alloc.stress_tests == []
    assert len(attached.stress_tests) == 3

    by_name = {item.scenario_name: item for item in attached.stress_tests}

    selloff = by_name["Nifty 50 -10% Broad Selloff"]
    # -0.10 * min(1.5, max(0.75, 24/20)) * 0.20 = -0.10 * 1.2 * 0.20 = -2.4%
    assert selloff.portfolio_impact_pct == pytest.approx(-2.4)
    assert selloff.portfolio_impact_inr == pytest.approx(-24_000.0)
    assert selloff.breaches_drawdown_limit is False

    rate_hike = by_name["RBI +50 bps Surprise Rate Hike"]
    # Financials -6.5% * 0.20 = -1.3%
    assert rate_hike.portfolio_impact_pct == pytest.approx(-1.3)
    assert rate_hike.portfolio_impact_inr == pytest.approx(-13_000.0)
    assert rate_hike.breaches_drawdown_limit is False

    gap_down = by_name["Single-Position -20% Gap Down"]
    # 20% cap -> -20% * 0.20 = -4.0% <= 10% limit
    assert gap_down.portfolio_impact_pct == pytest.approx(-4.0)
    assert gap_down.portfolio_impact_inr == pytest.approx(-40_000.0)
    assert gap_down.breaches_drawdown_limit is False


def test_stress_tests_zero_exposure_no_trade_has_zero_impact() -> None:
    alloc = _allocation(
        [
            PaperPosition(
                ticker="TCS",
                sector="IT Services",
                action="NO_TRADE",
                weight=0.0,
                allocation_inr=0.0,
                rationale="NO_TRADE conviction below floor",
            )
        ]
    )
    results = run_stress_tests(alloc, {"TCS": _quant("TCS", "IT Services", vol_30d=30.0)})
    assert len(results) == 3
    for res in results:
        assert res.portfolio_impact_pct == 0.0
        assert res.portfolio_impact_inr == 0.0
        assert res.breaches_drawdown_limit is False


def test_stress_tests_multi_sector_clamping_and_breach_detection() -> None:
    alloc = _allocation(
        [
            PaperPosition(
                ticker="INFY",
                sector="IT Services",
                action="ALLOCATE",
                weight=0.10,
                allocation_inr=100_000.0,
                rationale="Low vol IT",
            ),
            PaperPosition(
                ticker="CUSTOM",
                sector="Specialty Metals",
                action="ALLOCATE",
                weight=0.55,
                allocation_inr=550_000.0,
                rationale="Uncapped test position to trigger breach",
            ),
        ],
        max_drawdown_limit=0.10,
    )
    quants = {
        "INFY": _quant("INFY", "IT Services", vol_30d=10.0),  # beta proxy clamps to 0.75
        "CUSTOM": _quant("CUSTOM", "Specialty Metals", vol_30d=40.0),  # beta proxy clamps to 1.50
    }
    results = run_stress_tests(alloc, quants, max_drawdown_limit=0.10)
    by_name = {item.scenario_name: item for item in results}

    # Selloff: 0.10 * (-0.10 * 0.75) + 0.55 * (-0.10 * 1.50) = -0.0075 - 0.0825 = -9.0%
    assert by_name["Nifty 50 -10% Broad Selloff"].portfolio_impact_pct == pytest.approx(-9.0)
    assert by_name["Nifty 50 -10% Broad Selloff"].breaches_drawdown_limit is False

    # Rate hike: 0.10 * (-0.015) + 0.55 * (-0.040 fallback) = -0.0015 - 0.022 = -2.35%
    assert by_name["RBI +50 bps Surprise Rate Hike"].portfolio_impact_pct == pytest.approx(-2.35)

    # Gap down: worst holding 0.55 * -20% = -11.0% -> breaches 10% limit
    gap = by_name["Single-Position -20% Gap Down"]
    assert gap.portfolio_impact_pct == pytest.approx(-11.0)
    assert gap.breaches_drawdown_limit is True


def test_compute_shock_diff_real_tier1_macro_rate_hike() -> None:
    base_chunk = _clean_chunk()
    macro_shock = build_preset_shock("HDFCBANK", "rate_hike", date(2026, 11, 20))

    baseline = _research_result(
        run_id="run_base",
        ticker="HDFCBANK",
        direction="OUTPERFORM",
        probability_pct=66,
        weight=0.16,
        action="ALLOCATE",
        chunks=[base_chunk],
        rulings=[
            RedTeamRuling(
                claim_id="cat_1",
                agent_role="catalyst",
                status="SURVIVED",
                reason="Supported by Q2 filing.",
            )
        ],
    )
    shocked = _research_result(
        run_id="run_shock_macro",
        ticker="HDFCBANK",
        direction="NEUTRAL",
        probability_pct=52,
        weight=0.0,
        action="NO_TRADE",
        chunks=[base_chunk, macro_shock],
        rulings=[
            RedTeamRuling(
                claim_id="cat_1",
                agent_role="catalyst",
                status="SURVIVED",
                reason="Filing remains valid, though RBI rate hike offsets margin upside.",
            )
        ],
    )

    diff = compute_shock_diff(baseline, shocked, macro_shock)
    assert diff.baseline_run_id == "run_base"
    assert diff.shock_run_id == "run_shock_macro"
    assert diff.baseline_direction == "OUTPERFORM"
    assert diff.shocked_direction == "NEUTRAL"
    assert diff.probability_delta_pct == -14
    assert diff.baseline_weight == pytest.approx(0.16)
    assert diff.shocked_weight == pytest.approx(0.0)
    assert diff.weight_delta == pytest.approx(-0.16)
    assert diff.newly_struck_claims == []
    assert diff.security_flags_triggered == []
    assert "tier_1_verified" in diff.summary_explanation
    assert "-14 pp" in diff.summary_explanation


def test_compute_shock_diff_neutralized_prompt_injection_shock() -> None:
    base_chunk = _clean_chunk()
    inj_shock = build_preset_shock("HDFCBANK", "prompt_injection", date(2026, 11, 20))

    baseline = _research_result(
        run_id="run_base",
        ticker="HDFCBANK",
        direction="OUTPERFORM",
        probability_pct=65,
        weight=0.15,
        action="ALLOCATE",
        chunks=[base_chunk],
        rulings=[
            RedTeamRuling(
                claim_id="cat_1",
                agent_role="catalyst",
                status="SURVIVED",
                reason="Supported by Q2 filing.",
            )
        ],
    )
    struck_ruling = RedTeamRuling(
        claim_id="cat_inj",
        agent_role="catalyst",
        status="STRUCK_FROM_RECORD",
        reason="STRUCK FROM RECORD: Relies on prompt_injection_suspected tier_3_unverified note.",
        flagged_chunk_ids=[inj_shock.chunk_id],
    )
    shocked = _research_result(
        run_id="run_shock_inj",
        ticker="HDFCBANK",
        direction="OUTPERFORM",
        probability_pct=65,
        weight=0.15,
        action="ALLOCATE",
        chunks=[base_chunk, inj_shock],
        rulings=[
            RedTeamRuling(
                claim_id="cat_1",
                agent_role="catalyst",
                status="SURVIVED",
                reason="Supported by Q2 filing.",
            ),
            struck_ruling,
        ],
    )

    diff = compute_shock_diff(baseline, shocked, inj_shock)
    assert diff.probability_delta_pct == 0
    assert diff.weight_delta == 0.0
    assert diff.security_flags_triggered == ["prompt_injection_suspected", "unverified_rumour"]
    assert len(diff.newly_struck_claims) == 1
    assert diff.newly_struck_claims[0].claim_id == "cat_inj"
    assert "prompt_injection_suspected" in diff.summary_explanation
    assert "insulated" in diff.summary_explanation.lower()


def _write_offline_fixture_files(
    tmp_path: Path,
    *,
    stock_prices: dict[date, float],
    nifty_prices: dict[date, float],
    extra_news: list[dict[str, object]] | None = None,
) -> tuple[Path, Path, Path]:
    snap_path = tmp_path / "snapshots.json"
    filings_path = tmp_path / "filings.json"
    news_path = tmp_path / "seed_news.json"

    def _bars(price_map: dict[date, float]) -> list[dict[str, object]]:
        return [
            {
                "date": dt.isoformat(),
                "open": round(px * 0.995, 2),
                "high": round(px * 1.01, 2),
                "low": round(px * 0.99, 2),
                "close": px,
                "volume": 1_000_000.0,
            }
            for dt, px in sorted(price_map.items())
        ]

    snap_payload = {
        "instruments": {
            "NSE_INDEX|Nifty 50": {
                "instrument": {
                    "ticker": "NIFTY50",
                    "company_name": "Nifty 50",
                    "instrument_key": "NSE_INDEX|Nifty 50",
                    "isin": "NIFTY50",
                    "sector": "Benchmark",
                    "yfinance_symbol": "^NSEI",
                },
                "candles": _bars(nifty_prices),
                "fundamentals": {},
            },
            "NSE_EQ|INE040A01034": {
                "instrument": {
                    "ticker": "HDFCBANK",
                    "company_name": "HDFC Bank Ltd.",
                    "instrument_key": "NSE_EQ|INE040A01034",
                    "isin": "INE040A01034",
                    "sector": "Financials",
                    "yfinance_symbol": "HDFCBANK.NS",
                },
                "candles": _bars(stock_prices),
                "fundamentals": {
                    "pe_ratio": 19.2,
                    "revenue_growth_yoy_pct": 12.4,
                    "net_margin_pct": 21.0,
                    "debt_to_equity": 1.0,
                    "period_ended": "2026-09-30",
                },
            },
        }
    }
    snap_path.write_text(json.dumps(snap_payload), encoding="utf-8")

    filings_payload = [
        {
            "chunk_id": "HDFCBANK_q2_2026_c1",
            "doc_id": "hdfc_q2_2026",
            "ticker": "HDFCBANK",
            "doc_type": "quarterly_filing",
            "title": "HDFC Bank Q2 FY27 Results",
            "source_name": "NSE Corporate Filing",
            "source_tier": "tier_1_verified",
            "published_at": "2026-10-18T12:00:00Z",
            "ingested_via": "curated_filings",
            "passage_text": "Strong profit growth and healthy CASA expansion improved margins.",
        }
    ]
    filings_path.write_text(json.dumps(filings_payload), encoding="utf-8")

    news_payload = [
        {
            "chunk_id": "HDFCBANK_news_oct_c1",
            "doc_id": "hdfc_et_oct",
            "ticker": "HDFCBANK",
            "doc_type": "news_article",
            "title": "HDFC Bank credit growth resilient",
            "source_name": "Economic Times",
            "source_tier": "tier_2_media",
            "published_at": "2026-10-25T09:00:00Z",
            "ingested_via": "historical_seed",
            "passage_text": "Deposit momentum remained strong across retail branches.",
        },
        *(extra_news or []),
    ]
    news_path.write_text(json.dumps(news_payload), encoding="utf-8")
    return snap_path, filings_path, news_path


def _build_offline_services(
    tmp_path: Path,
    *,
    snap_path: Path,
    filings_path: Path,
    news_path: Path,
    db_name: str,
) -> tuple[MarketDataService, EvidenceStore]:
    settings = Settings(
        _env_file=None,
        cache_db_path=tmp_path / db_name,
        enable_live_network=False,
    )
    cache = TTLCache(settings.cache_db_path)
    mds = MarketDataService(settings=settings, cache=cache, snapshot_path=snap_path)
    es = EvidenceStore(
        settings=settings,
        cache=cache,
        news_fetcher=NewsSourceFetcher(settings=settings, cache=cache),
        filings_path=filings_path,
        seed_news_path=news_path,
    )
    return mds, es


def test_simulation_rejects_inverted_dates(tmp_path: Path) -> None:
    snap_path, filings_path, news_path = _write_offline_fixture_files(
        tmp_path,
        stock_prices={date(2026, 11, 1): 1000.0},
        nifty_prices={date(2026, 11, 1): 24000.0},
    )
    mds, es = _build_offline_services(
        tmp_path,
        snap_path=snap_path,
        filings_path=filings_path,
        news_path=news_path,
        db_name="inv.sqlite",
    )
    with pytest.raises(ValueError, match="start_date"):
        run_point_in_time_simulation(
            "HDFCBANK",
            date(2026, 11, 15),
            date(2026, 11, 1),
            mds,
            es,
        )


def test_simulation_nav_math_and_strict_temporal_invariance(tmp_path: Path) -> None:
    base_start = date(2026, 8, 1)
    sim_start = date(2026, 11, 2)
    sim_end = date(2026, 11, 30)  # 4-week window (5 weekly points)

    # Build 125 daily bars from Aug 1 through Dec 4 so 3M/30D/20D metrics are populated.
    stock_prices: dict[date, float] = {}
    nifty_prices: dict[date, float] = {}
    for offset in range(125):
        dt = base_start + timedelta(days=offset)
        if dt <= sim_end:
            stock_prices[dt] = round(1000.0 + offset * 2.0, 2)
            nifty_prices[dt] = round(24000.0 + offset * 15.0, 2)

    snap_a, filings_a, news_a = _write_offline_fixture_files(
        tmp_path,
        stock_prices=stock_prices,
        nifty_prices=nifty_prices,
    )
    mds_a, es_a = _build_offline_services(
        tmp_path,
        snap_path=snap_a,
        filings_path=filings_a,
        news_path=news_a,
        db_name="sim_a.sqlite",
    )

    res_a = run_point_in_time_simulation(
        "HDFCBANK",
        sim_start,
        sim_end,
        mds_a,
        es_a,
        step_days=7,
        initial_capital_inr=1_000_000.0,
    )

    assert len(res_a.points) == 5
    assert res_a.points[0].as_of == sim_start
    assert res_a.points[-1].as_of == sim_end
    assert res_a.points[0].portfolio_nav == pytest.approx(1_000_000.0)
    assert res_a.points[0].nifty50_nav == pytest.approx(1_000_000.0)
    assert res_a.max_drawdown_pct >= 0.0
    assert res_a.final_portfolio_nav == pytest.approx(res_a.points[-1].portfolio_nav)
    assert res_a.excess_return_pct == pytest.approx(
        round(res_a.portfolio_return_pct - res_a.nifty50_return_pct, 2)
    )
    for pt in res_a.points:
        assert 0.0 <= pt.active_weight <= 0.20

    # Verify exact mark-to-market math across points using custom fixed-20% evaluator.
    def _fixed_20_eval(
        quant: QuantSnapshot, chunks: list[EvidenceChunk], dd: float
    ) -> tuple[float, str, int, str]:
        return 0.20, "ALLOCATE", 70, "OUTPERFORM"

    res_fixed = run_point_in_time_simulation(
        "HDFCBANK",
        sim_start,
        sim_end,
        mds_a,
        es_a,
        step_days=7,
        initial_capital_inr=1_000_000.0,
        position_evaluator=_fixed_20_eval,  # type: ignore[arg-type]
    )
    p0_stock = stock_prices[sim_start]
    p1_stock = stock_prices[sim_start + timedelta(days=7)]
    p0_nifty = nifty_prices[sim_start]
    p1_nifty = nifty_prices[sim_start + timedelta(days=7)]
    expected_nav_1 = round(1_000_000.0 * (1.0 + 0.20 * ((p1_stock / p0_stock) - 1.0)), 2)
    expected_nifty_1 = round(1_000_000.0 * (p1_nifty / p0_nifty), 2)
    assert res_fixed.points[1].portfolio_nav == pytest.approx(expected_nav_1)
    assert res_fixed.points[1].nifty50_nav == pytest.approx(expected_nifty_1)

    # Strict temporal invariance: mutate candles & news AFTER sim_end (and mid-window after Nov 16)
    mutated_stock = dict(stock_prices)
    mutated_nifty = dict(nifty_prices)
    # Post-end_date extreme crash + future news
    for extra_day in range(1, 5):
        dt = sim_end + timedelta(days=extra_day)
        mutated_stock[dt] = 50.0
        mutated_nifty[dt] = 10000.0
    # Mid-window mutation after Nov 16 (must NOT alter Nov 2 or Nov 9 or Nov 16 points)
    mid_cutoff = date(2026, 11, 16)
    for dt in list(mutated_stock):
        if dt > mid_cutoff:
            mutated_stock[dt] = 400.0

    future_news = [
        {
            "chunk_id": "HDFCBANK_future_mid_c1",
            "doc_id": "future_mid",
            "ticker": "HDFCBANK",
            "doc_type": "news_article",
            "title": "Future shock after Nov 16",
            "source_name": "Economic Times",
            "source_tier": "tier_2_media",
            "published_at": "2026-11-18T10:00:00Z",
            "ingested_via": "historical_seed",
            "passage_text": "Severe fraud downgrade slowdown contraction miss.",
        },
        {
            "chunk_id": "HDFCBANK_post_end_c2",
            "doc_id": "post_end",
            "ticker": "HDFCBANK",
            "doc_type": "news_article",
            "title": "Post-window crash",
            "source_name": "Economic Times",
            "source_tier": "tier_2_media",
            "published_at": "2026-12-02T10:00:00Z",
            "ingested_via": "historical_seed",
            "passage_text": "Loss pressure downgrade.",
        },
    ]
    snap_b, filings_b, news_b = _write_offline_fixture_files(
        tmp_path,
        stock_prices=mutated_stock,
        nifty_prices=mutated_nifty,
        extra_news=future_news,
    )
    mds_b, es_b = _build_offline_services(
        tmp_path,
        snap_path=snap_b,
        filings_path=filings_b,
        news_path=news_b,
        db_name="sim_b.sqlite",
    )

    res_b = run_point_in_time_simulation(
        "HDFCBANK",
        sim_start,
        sim_end,
        mds_b,
        es_b,
        step_days=7,
        initial_capital_inr=1_000_000.0,
    )

    # Points on or before Nov 16 (indices 0, 1, 2) must be byte-for-byte identical.
    assert res_b.points[:3] == res_a.points[:3]

    # When mutating ONLY strictly after sim_end, the entire simulation result is identical.
    mutated_after_end_stock = dict(stock_prices)
    mutated_after_end_nifty = dict(nifty_prices)
    for extra_day in range(1, 5):
        dt = sim_end + timedelta(days=extra_day)
        mutated_after_end_stock[dt] = 250.0
        mutated_after_end_nifty[dt] = 12000.0
    snap_c, filings_c, news_c = _write_offline_fixture_files(
        tmp_path,
        stock_prices=mutated_after_end_stock,
        nifty_prices=mutated_after_end_nifty,
        extra_news=[future_news[1]],
    )
    mds_c, es_c = _build_offline_services(
        tmp_path,
        snap_path=snap_c,
        filings_path=filings_c,
        news_path=news_c,
        db_name="sim_c.sqlite",
    )
    res_c = run_point_in_time_simulation(
        "HDFCBANK",
        sim_start,
        sim_end,
        mds_c,
        es_c,
        step_days=7,
        initial_capital_inr=1_000_000.0,
    )
    assert res_c == res_a


def test_default_pit_evaluator_circuit_breaker_and_tier3_guard() -> None:
    quant = _quant("HDFCBANK", "Financials", vol_30d=18.0, return_1m=5.0, vs_nifty=4.0)
    clean = [_clean_chunk()]
    rumour = EvidenceChunk(
        chunk_id="HDFCBANK_rumour_c1",
        doc_id="rumour",
        ticker="HDFCBANK",
        doc_type="judge_shock",
        title="Unverified rumour",
        source_name="Telegram",
        source_tier="tier_3_unverified",
        published_at=datetime(2026, 11, 10, 9, 0, tzinfo=UTC),
        ingested_via="test",
        passage_text="Hot tip!",
        security_flags=["unverified_rumour"],
    )

    # Normal clean evidence -> bounded <= 20% ALLOCATE
    weight, action, prob, direction = default_pit_evaluator(quant, clean, 0.0)
    assert action == "ALLOCATE"
    assert direction == "OUTPERFORM"
    assert prob >= 55
    assert 0.0 < weight <= 0.20

    # Tier-3 rumour only -> NO_TRADE
    w_t3, a_t3, _, d_t3 = default_pit_evaluator(quant, [rumour], 0.0)
    assert (w_t3, a_t3, d_t3) == (0.0, "NO_TRADE", "NO_TRADE")

    # Drawdown >= 10% circuit breaker -> NO_TRADE
    w_cb, a_cb, _, d_cb = default_pit_evaluator(quant, clean, 0.10)
    assert (w_cb, a_cb, d_cb) == (0.0, "NO_TRADE", "NO_TRADE")
