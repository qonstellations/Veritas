"""Offline CLI seeder generating data/demo_portfolio_snapshot.json for instant zero-LLM loads."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from veritas.agents.llm import (
    LLMConfigurationError,
    LLMInvocationError,
    LLMQuotaExceededError,
)
from veritas.api.service import VeritasService
from veritas.data.watchlist import list_watchlist
from veritas.portfolio.allocator import PortfolioCandidate, rebalance_portfolio
from veritas.schemas.portfolio import DemoPortfolioSnapshot, ResearchRunResult

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_OUTPUT = _REPO_ROOT / "data" / "demo_portfolio_snapshot.json"


def seed_demo_portfolio(
    *,
    tickers: list[str] | None = None,
    as_of: date | None = None,
    lookback_days: int = 30,
    horizon_weeks: int = 4,
    delay_seconds: float = 15.0,
    output_path: Path = _DEFAULT_OUTPUT,
    service: VeritasService | None = None,
) -> DemoPortfolioSnapshot:
    """Run full VERITAS pipeline across core watchlist stocks with rate-limit pacing."""
    svc = service or VeritasService()
    effective_as_of = as_of or date.today()
    effective_start = effective_as_of - timedelta(days=max(1, lookback_days))
    target_tickers = tickers or [inst.ticker for inst in list_watchlist()]

    runs: list[ResearchRunResult] = []
    for idx, symbol in enumerate(target_tickers):
        print(
            f"[{idx + 1}/{len(target_tickers)}] Researching {symbol} "
            f"({effective_start.isoformat()} .. {effective_as_of.isoformat()})..."
        )
        run: ResearchRunResult | None = None
        for attempt in range(3):
            try:
                run = svc.run_research(
                    symbol,
                    start_date=effective_start,
                    as_of=effective_as_of,
                    horizon_weeks=horizon_weeks,
                    use_cache=False,
                )
                break
            except LLMQuotaExceededError as exc:
                if exc.error_code == "RATE_LIMIT_MINUTE" and attempt < 2:
                    wait_sec = max(delay_seconds, float(exc.retry_after_seconds))
                    print(f"  Rate-limit hit on {symbol}; sleeping {wait_sec:.0f}s before retry...")
                    time.sleep(wait_sec)
                    continue
                raise
            except LLMInvocationError as exc:
                if (
                    not isinstance(exc, LLMConfigurationError)
                    and attempt < 2
                    and any(tok in str(exc) for tok in ("503", "502", "504", "Connection error"))
                ):
                    wait_sec = max(15.0, float(delay_seconds))
                    print(
                        f"  Transient upstream error on {symbol} ({exc}); "
                        f"sleeping {wait_sec:.0f}s before retry..."
                    )
                    time.sleep(wait_sec)
                    continue
                raise

        if run is not None:
            runs.append(run)
            print(
                f"  -> {run.ticker}: {run.chair.probability_pct}% {run.chair.direction} "
                f"(sources={len(run.evidence_chunks)}/{run.total_sources_fetched})"
            )

        if idx < len(target_tickers) - 1 and delay_seconds > 0:
            print(f"  Waiting {delay_seconds:.0f}s to respect free-tier RPM limits...")
            time.sleep(delay_seconds)

    candidates = [
        PortfolioCandidate(
            quant=r.quant_snapshot,
            evidence_chunks=r.evidence_chunks,
            red_team=r.red_team,
            chair=r.chair,
            citation_report=r.citation_report,
        )
        for r in runs
    ]
    allocation = rebalance_portfolio(candidates, settings=svc.settings, current_drawdown_pct=0.0)

    # Pick highest-weight allocated stock (or first run) for historical equity curve preview.
    allocated_sorted = sorted(
        (pos for pos in allocation.positions if pos.action == "ALLOCATE"),
        key=lambda p: p.weight,
        reverse=True,
    )
    sim_ticker = allocated_sorted[0].ticker if allocated_sorted else runs[0].ticker
    simulation = svc.run_simulation(
        ticker=sim_ticker,
        start_date=effective_start,
        end_date=effective_as_of,
        step_days=7,
    )

    snapshot = DemoPortfolioSnapshot(
        generated_at=datetime.now(UTC),
        as_of=effective_as_of,
        start_date=effective_start,
        horizon_weeks=horizon_weeks,
        runs=runs,
        allocation=allocation,
        simulation=simulation,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(snapshot.model_dump_json(indent=2), encoding="utf-8")
    print(f"\nSaved pre-computed demo snapshot to {output_path} ({len(runs)} stocks).")
    return snapshot


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Seed data/demo_portfolio_snapshot.json with free-tier RPM pacing."
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=15.0,
        help="Seconds to pause between stocks to avoid 429 RPM errors (default: 15).",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Lookback window in days (default: 30).",
    )
    parser.add_argument(
        "--as-of",
        type=str,
        default=None,
        help="Optional ISO YYYY-MM-DD end date (defaults to today).",
    )
    parser.add_argument(
        "--tickers",
        type=str,
        default=None,
        help="Optional comma-separated NSE tickers (defaults to curated watchlist).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=_DEFAULT_OUTPUT,
        help=f"Output snapshot JSON path (default: {_DEFAULT_OUTPUT}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])
    as_of_date = date.fromisoformat(args.as_of) if args.as_of else date.today()
    tickers = (
        [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
        if args.tickers
        else None
    )
    seed_demo_portfolio(
        tickers=tickers,
        as_of=as_of_date,
        lookback_days=args.days,
        delay_seconds=max(0.0, args.delay),
        output_path=args.output,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
