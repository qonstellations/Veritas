"""Offline tests for /api/shock/parse SSRF/document parsing and custom portfolio sizing."""

from __future__ import annotations

import base64
import json
import zlib
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

from veritas.api.app import create_app
from veritas.api.service import VeritasService
from veritas.config import Settings
from veritas.data.shock_parser import parse_shock_source, validate_public_http_url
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
from veritas.schemas.portfolio import PaperAllocation, ResearchRunResult


@pytest.mark.parametrize(
    "bad_url",
    [
        "ftp://example.com/file.txt",
        "http://localhost:8000/secret",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.5/internal",
        "https://user:pass@example.com/news",
        "http://metadata.internal/token",
    ],
)
def test_validate_public_http_url_blocks_ssrf_targets(bad_url: str) -> None:
    with pytest.raises(ValueError):
        validate_public_http_url(bad_url)


def test_parse_shock_source_text_and_documents() -> None:
    text_res = parse_shock_source(
        mode="text",
        text="SEBI tightens F&O position limits for midcap names effective next month.",
    )
    assert text_res.detected_format == "text"
    assert text_res.source_tier == "tier_3_unverified"
    assert "SEBI tightens" in text_res.passage_text

    doc_payload = json.dumps(
        {
            "headline": "Reliance Retail Margin Note",
            "passage_text": "Channel EBITDA margins improved 40 bps YoY in Q2.",
        }
    ).encode("utf-8")
    json_res = parse_shock_source(
        mode="document",
        filename="note.json",
        content_base64=base64.b64encode(doc_payload).decode("ascii"),
    )
    assert json_res.detected_format == "json"
    assert json_res.headline == "Reliance Retail Margin Note"
    assert "EBITDA margins" in json_res.passage_text

    # Synthetic compressed PDF stream with digital text inside BT ... ET
    stream_bytes = zlib.compress(
        b"BT /F1 12 Tf 72 720 Td (HDFC Bank Q3 deposit update grows 14 percent.) Tj ET"
    )
    fake_pdf = b"%PDF-1.4\n1 0 obj << /Length 99 >> stream\n" + stream_bytes + b"\nendstream\n%%EOF"
    pdf_res = parse_shock_source(
        mode="document",
        filename="filing.pdf",
        content_base64=base64.b64encode(fake_pdf).decode("ascii"),
    )
    assert pdf_res.detected_format == "pdf"
    assert "HDFC Bank Q3 deposit update" in pdf_res.passage_text


def test_parse_shock_url_extracts_html_and_infers_tier(monkeypatch: pytest.MonkeyPatch) -> None:
    html = (
        "<html><head>"
        "<meta property='og:title' content='RBI Announces Liquidity Facility' />"
        "<meta property='og:site_name' content='Reserve Bank of India' />"
        "</head><body><article>"
        "<p>RBI introduces a targeted liquidity adjustment measure for Indian banks today.</p>"
        "</article></body></html>"
    )

    monkeypatch.setattr(
        "veritas.data.shock_parser.socket.getaddrinfo",
        lambda host, port: [(2, 1, 6, "", ("93.184.216.34", 443))],
    )

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "text/html; charset=utf-8"}
        content = html.encode("utf-8")

    class _FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def get(self, url: str):
            return _FakeResp()

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    res = parse_shock_source(mode="url", url="https://www.rbi.org.in/press/liquidity")
    assert res.headline == "RBI Announces Liquidity Facility"
    assert res.source_name == "Reserve Bank of India"
    assert res.source_tier == "tier_1_verified"
    assert res.url == "https://www.rbi.org.in/press/liquidity"
    assert "targeted liquidity adjustment" in res.passage_text


def _stub_research_run(ticker: str, sector: str, prob: int) -> ResearchRunResult:
    as_of = date(2026, 12, 9)
    pub_dt = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    quant = QuantSnapshot(
        ticker=ticker,
        instrument_key=f"NSE_EQ|{ticker}",
        sector=sector,
        as_of=as_of,
        source="cache",
        price_metrics=PriceMetrics(
            last_close=1500.0,
            return_1m_pct=4.5,
            return_3m_pct=8.2,
            vs_nifty50_3m_pct=3.1,
            annualized_volatility_30d=18.0,
            volume_ratio_20d=1.2,
        ),
        fundamentals=Fundamentals(),
    )
    chunk = EvidenceChunk(
        chunk_id=f"{ticker}_C1",
        doc_id=f"{ticker}_D1",
        ticker=ticker,
        doc_type="quarterly_filing",
        title=f"{ticker} Q2 Release",
        source_name="NSE Filing",
        source_tier="tier_1_verified",
        url="https://www.nseindia.com",
        published_at=pub_dt,
        ingested_via="filings_seed",
        passage_text=f"{ticker} posted resilient operating margins and steady cash conversion.",
    )
    claim_cat = AgentClaim(
        claim_id=f"{ticker}_CAT_1",
        agent_role="catalyst",
        statement="Margins remain resilient.",
        cited_chunk_ids=[chunk.chunk_id],
        quant_refs=["last_close"],
    )
    return ResearchRunResult(
        run_id=f"run-{ticker}",
        ticker=ticker,
        as_of=as_of,
        quant_snapshot=quant,
        evidence_chunks=[chunk],
        catalyst=CatalystBrief(summary="Steady upside.", claims=[claim_cat]),
        forensic=ForensicBrief(summary="Moderate multiples.", claims=[]),
        red_team=RedTeamAudit(
            summary="No issues.",
            rulings=[
                RedTeamRuling(
                    claim_id=claim_cat.claim_id,
                    agent_role="catalyst",
                    status="SURVIVED",
                    reason="Backed by official filing.",
                )
            ],
        ),
        chair=ChairThesis(
            plain_english_summary=f"{ticker} holds steady upside over 4 weeks.",
            direction="OUTPERFORM",
            probability_pct=prob,
            horizon_weeks=4,
            forecast_statement=f"{prob}% chance to beat Nifty 50 in 4 weeks.",
            cited_chunk_ids=[chunk.chunk_id],
            surviving_claim_ids=[claim_cat.claim_id],
            invalidation_triggers=["Drop below 10% margin."],
            disclosures=["Educational research only; not financial advice."],
        ),
        citation_report=CitationVerificationReport(
            passed=True,
            total_citations_checked=1,
            valid_citations=1,
            citation_accuracy_pct=100.0,
        ),
        portfolio_allocation=PaperAllocation(
            capital_inr=1_000_000.0,
            positions=[],
            cash_weight=1.0,
            cash_inr=1_000_000.0,
            no_trade_reasons=[],
            max_single_position_cap=0.20,
            max_sector_cap=0.35,
            max_drawdown_limit=0.10,
            stress_tests=[],
        ),
        telemetry=RunTelemetry(model_analyst="test-model", model_chair="test-model", latency_ms=10),
    )


def test_api_shock_parse_and_custom_portfolio_rebalance(tmp_path: Path) -> None:
    settings = Settings(cache_db_path=tmp_path / "cache.sqlite")
    service = VeritasService(settings=settings)
    service.run_research = MagicMock(
        side_effect=[
            _stub_research_run("TCS", "Information Technology", 72),
            _stub_research_run("INFY", "Information Technology", 68),
        ]
    )

    app = create_app(service=service)
    client = TestClient(app)

    parse_resp = client.post(
        "/api/shock/parse",
        json={
            "mode": "text",
            "text": "Rumour claims unannounced tax raid on Bengaluru office without filing.",
        },
    )
    assert parse_resp.status_code == 200
    assert parse_resp.json()["detected_format"] == "text"

    rebalance_resp = client.post(
        "/api/portfolio/rebalance",
        json={
            "tickers": ["TCS", "INFY"],
            "paper_capital_inr": 500_000.0,
            "max_single_position_weight": 0.25,
            "max_sector_weight": 0.40,
            "max_drawdown_limit": 0.12,
            "min_conviction_for_trade": 60,
        },
    )
    assert rebalance_resp.status_code == 200
    body = rebalance_resp.json()
    assert body["capital_inr"] == 500_000.0
    assert body["max_single_position_cap"] == 0.25
    assert body["max_sector_cap"] == 0.40
    assert body["max_drawdown_limit"] == 0.12
    assert sum(pos["weight"] for pos in body["positions"]) <= 0.4001
    # Verify per-call settings did NOT mutate global defaults.
    assert service.settings.paper_capital_inr == 1_000_000.0
