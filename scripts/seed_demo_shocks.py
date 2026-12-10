"""CLI seeder generating data/demo_shock_cache.json for instant pre-cached Market Shocks."""

from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from veritas.agents.llm import (
    LLMConfigurationError,
    LLMInvocationError,
    LLMQuotaExceededError,
)
from veritas.api.service import VeritasService
from veritas.schemas.evidence import ShockInput, ShockPreset
from veritas.schemas.portfolio import DemoShockCacheEntry, DemoShockCacheSnapshot, ShockDiffResult

_REPO_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_OUTPUT = _REPO_ROOT / "data" / "demo_shock_cache.json"
_ALL_PRESETS: tuple[ShockPreset, ...] = ("rate_hike", "fake_fraud_rumour", "prompt_injection")


def _write_snapshot(
    output_path: Path, entries: list[DemoShockCacheEntry]
) -> DemoShockCacheSnapshot:
    snapshot = DemoShockCacheSnapshot(
        generated_at=datetime.now(UTC),
        entries=entries,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(snapshot.model_dump_json(indent=2), encoding="utf-8")
    return snapshot


def seed_demo_shocks(
    *,
    tickers: list[str] | None = None,
    presets: list[ShockPreset] | None = None,
    delay_seconds: float = 20.0,
    cache_only: bool = False,
    output_path: Path = _DEFAULT_OUTPUT,
    service: VeritasService | None = None,
) -> DemoShockCacheSnapshot:
    """Seed pre-computed Market Shock diffs for demo watchlist stocks into data/."""
    svc = service or VeritasService()
    demo = svc.get_demo_portfolio()
    if demo is None or not demo.runs:
        raise RuntimeError(
            "data/demo_portfolio_snapshot.json is required before seeding demo shocks."
        )

    runs_by_ticker = {run.ticker.strip().upper(): run for run in demo.runs}
    target_tickers = [t.strip().upper() for t in (tickers or ["HDFCBANK", "RELIANCE"]) if t.strip()]
    target_presets: list[ShockPreset] = presets or list(_ALL_PRESETS)
    model_id = svc._resolved_model_id()

    entries_by_key: dict[str, DemoShockCacheEntry] = {}
    if output_path.is_file():
        try:
            existing = DemoShockCacheSnapshot.model_validate_json(
                output_path.read_text(encoding="utf-8")
            )
            for item in existing.entries:
                entries_by_key[item.cache_key] = item
        except Exception:
            pass

    pairs = [(sym, preset) for sym in target_tickers for preset in target_presets]

    for idx, (symbol, preset) in enumerate(pairs):
        baseline = runs_by_ticker.get(symbol)
        if baseline is None:
            print(f"[{idx + 1}/{len(pairs)}] Skipping {symbol} (missing from demo snapshot).")
            continue

        shock = ShockInput(preset=preset)
        cache_key = svc._shock_cache_key(
            baseline.ticker,
            start_date=baseline.start_date,
            as_of=baseline.as_of,
            horizon_weeks=baseline.chair.horizon_weeks,
            current_drawdown_pct=0.0,
            shock=shock,
            model_id=model_id,
        )

        cached = svc.get_cached_shock(
            shock,
            baseline_run_id=baseline.run_id,
            horizon_weeks=baseline.chair.horizon_weeks,
        )
        was_live_call = False
        diff: ShockDiffResult | None = cached

        if diff is not None:
            print(
                f"[{idx + 1}/{len(pairs)}] {symbol} / {preset}: cache hit -> "
                f"{diff.baseline_probability_pct}% -> {diff.shocked_probability_pct}% "
                f"({diff.shocked_direction})"
            )
        elif cache_only:
            print(f"[{idx + 1}/{len(pairs)}] {symbol} / {preset}: skipped (not in cache).")
            continue
        else:
            print(f"[{idx + 1}/{len(pairs)}] Running live shock {symbol} / {preset}...")
            for attempt in range(3):
                try:
                    diff = svc.run_shock(
                        shock,
                        baseline_run_id=baseline.run_id,
                        horizon_weeks=baseline.chair.horizon_weeks,
                        use_cache=True,
                    )
                    was_live_call = True
                    break
                except LLMQuotaExceededError as exc:
                    if exc.error_code == "RATE_LIMIT_MINUTE" and attempt < 2:
                        wait_sec = max(delay_seconds, float(exc.retry_after_seconds))
                        print(f"  Rate-limit hit; sleeping {wait_sec:.0f}s before retry...")
                        time.sleep(wait_sec)
                        continue
                    raise
                except LLMInvocationError as exc:
                    if (
                        not isinstance(exc, LLMConfigurationError)
                        and attempt < 2
                        and any(
                            tok in str(exc) for tok in ("503", "502", "504", "Connection error")
                        )
                    ):
                        wait_sec = max(15.0, float(delay_seconds))
                        print(
                            f"  Transient error ({exc}); sleeping {wait_sec:.0f}s before retry..."
                        )
                        time.sleep(wait_sec)
                        continue
                    raise

            if diff is not None:
                print(
                    f"  -> {symbol} / {preset}: {diff.baseline_probability_pct}% -> "
                    f"{diff.shocked_probability_pct}% ({diff.shocked_direction})"
                )

        if diff is not None:
            stored_diff = diff.model_copy(
                update={
                    "cache_hit": False,
                    "shocked": diff.shocked.model_copy(update={"sim_cache_hit": False}),
                }
            )
            entries_by_key[cache_key] = DemoShockCacheEntry(
                cache_key=cache_key,
                ticker=baseline.ticker,
                start_date=baseline.start_date,
                as_of=baseline.as_of,
                horizon_weeks=baseline.chair.horizon_weeks,
                model_id=model_id,
                shock=shock,
                diff=stored_diff,
            )
            _write_snapshot(output_path, list(entries_by_key.values()))

        if was_live_call and idx < len(pairs) - 1 and delay_seconds > 0:
            print(f"  Waiting {delay_seconds:.0f}s to respect free-tier RPM limits...")
            time.sleep(delay_seconds)

    snapshot = _write_snapshot(output_path, list(entries_by_key.values()))
    print(f"Saved {len(snapshot.entries)} demo shock entries to {output_path}")
    return snapshot


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Seed data/demo_shock_cache.json with pre-computed Market Shock simulations."
    )
    parser.add_argument(
        "--tickers",
        type=str,
        default="HDFCBANK,RELIANCE",
        help="Comma-separated watchlist tickers (default: HDFCBANK,RELIANCE)",
    )
    parser.add_argument(
        "--presets",
        type=str,
        default=",".join(_ALL_PRESETS),
        help="Comma-separated presets (rate_hike,fake_fraud_rumour,prompt_injection)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=20.0,
        help="Delay in seconds between live LLM shock runs (default: 20)",
    )
    parser.add_argument(
        "--cache-only",
        action="store_true",
        help="Export only shock runs already present in .cache/veritas.sqlite (0 LLM calls)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=_DEFAULT_OUTPUT,
        help="Output JSON path (default: data/demo_shock_cache.json)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    presets: list[ShockPreset] = [
        p.strip()  # type: ignore[misc]
        for p in args.presets.split(",")
        if p.strip() in _ALL_PRESETS
    ]
    seed_demo_shocks(
        tickers=tickers,
        presets=presets or list(_ALL_PRESETS),
        delay_seconds=max(0.0, args.delay),
        cache_only=bool(args.cache_only),
        output_path=args.output,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
