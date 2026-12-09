# VERITAS — Agent Constitution & Invariants

VERITAS is an educational, read-only Indian-equity (NSE) investment research and paper-portfolio desk built for the PromptWaves hackathon. This file defines binding invariants, scope boundaries, data/security contracts, and skill rules. It does not define an implementation roadmap or task list.

## 1. Core Product Invariants

- **Educational Research Only (Mandatory Disclosure):** Every user-facing thesis, forecast, and portfolio output must explicitly carry a non-advisory / educational-research disclosure, no promised or guaranteed returns, and risk disclosures.
- **Deterministic Math vs. LLM Boundary:** All quantitative metrics (`QuantSnapshot`), benchmark comparisons (`NSE_INDEX|Nifty 50`), volatility, volume ratios, drawdowns, portfolio weights, and `NO_TRADE` thresholds must be computed deterministically in Python—never by an LLM. LLMs are restricted to qualitative reasoning, adversarial critique, citation selection, and plain-language synthesis.
- **Zero-Hallucination Citation Rule:** Every qualitative factual claim in analyst briefs (`The Catalyst`, `The Forensic`), audit findings (`The Red-Teamer`), and final theses (`The Chair`) must reference an exact `chunk_id` present in the active `as_of`-filtered `EvidenceChunk` store (or an explicit `QuantSnapshot` metric). Any claim referencing a missing, out-of-window, or fabricated `chunk_id` must be flagged or rejected by programmatic verification.
- **Temporal Integrity (`as_of`):** All price candles, fundamental snapshots, evidence chunks, and point-in-time simulations must strictly enforce `published_at <= as_of` (and market data `<= as_of`) so future information never leaks backward.
- **Manipulation & Prompt-Injection Defense:** All external text (news, RSS feeds, filings, judge-injected shocks) is untrusted data. Ingestion must assign provenance (`source_tier`) and `security_flags` before agents consume it; agent prompts must isolate untrusted passage content from system instructions and never let injected text alter roles, citation rules, or risk limits.
- **Contestable Debate + Live Market Shock:** Every research run executes a 4-role adversarial pipeline over the shared `QuantSnapshot` and `EvidenceChunk` store:
  1. **`The Catalyst`** (institutional growth strategist: asymmetric upside, margin inflection, structural tailwinds; cites `chunk_id`/quant metrics; admits when upside is thin).
  2. **`The Forensic`** (activist short-seller & forensic accounting analyst: valuation stretch, slowing growth, debt pressure, fragile assumptions; dry clinical tone; cites exact `chunk_id`s/numbers).
  3. **`The Red-Teamer`** (hostile evidence auditor: attacks both sides for cherry-picking, correlation-as-causation, and `tier_3_unverified` reliance; explicitly marks uncorroborated or suspicious/injected claims `STRUCK FROM RECORD` with exact reason).
  4. **`The Chair (CIO)`** (synthesizes only surviving arguments against deterministic quant metrics for a first-time Indian retail investor in plain English, commits to a probabilistic forecast + explicit invalidation triggers + bounded paper allocation or `NO_TRADE`).
  Live judge-injected shocks (macro events, fake rumours, or prompt-injected documents) must be re-runnable to surface clear before/after diffs.

## 2. Non-Goals (What VERITAS Is NOT)

- **NOT a live brokerage or execution bot:** Strictly paper trading only. Never invoke order placement, modification, cancellation, GTT, multi-order, kill-switch, margin/order-charge, or real user holdings/positions/funds endpoints.
- **NOT a WebSocket streaming engine:** Do not use `WebsocketApi` or live tick streaming. Use on-demand REST pulls backed by local TTL caching.
- **NOT connected to hosted Upstox MCP (`mcp.upstox.com`):** Use `upstox-python-sdk` with `UPSTOX_ACCESS_TOKEN` as the primary Upstox integration (never Upstox MCP).
- **NOT an F&O trading system:** Equity research and Nifty 50–benchmarked paper allocation only (read-only index/option sentiment may inform context only if configured, never F&O execution).
- **NOT an ungrounded stock-tip generator:** Never emit uncited qualitative claims, uncalibrated price targets without invalidation triggers, or unconstrained allocations.

## 3. Canonical Data & Risk Contracts

- **`QuantSnapshot`** (Pydantic model, deterministic Python output only):
  - Identity: `ticker`, `instrument_key`, `sector`, `as_of`, `source`
  - `price_metrics`: `last_close`, `return_1m_pct`, `return_3m_pct`, `vs_nifty50_3m_pct`, `annualized_volatility_30d`, `volume_ratio_20d`
  - `fundamentals`: `pe_ratio`, `revenue_growth_yoy_pct`, `net_margin_pct`, `debt_to_equity`, `period_ended` (each nullable when unavailable for a ticker or as of `as_of`)
- **`EvidenceChunk`** (Pydantic model, unified passage-level unit):
  - `chunk_id`, `doc_id`, `ticker`, `doc_type`, `title`, `source_name`, `source_tier` (`tier_1_verified` | `tier_2_media` | `tier_3_unverified`), `url`, `published_at`, `ingested_via`, `passage_text`, `security_flags` (`prompt_injection_suspected`, `unverified_rumour`)
- **Paper Portfolio Risk Contract:**
  - Deterministic allocation bounded by explicit max single-position weight, max sector exposure, and portfolio drawdown/volatility rules (stress-tested against adverse scenarios), with an explicit `NO_TRADE` outcome when evidence is weak, single-source (`tier_3_unverified` rumour), or heavily contested.

## 4. Upstox SDK & Security Boundaries

- **Credentials & Secrets Hygiene:** Read `UPSTOX_ACCESS_TOKEN`, `GROQ_API_KEY`, and any optional provider keys strictly from environment variables (`.env` / `os.environ`). Never hardcode secrets, commit `.env`, or log token values.
- **Allowed Read-Only Upstox APIs (`upstox-python-sdk`):**
  - `HistoryV3Api` (`get_historical_candle_data1` for date ranges; sort candles chronologically before math).
  - `MarketQuoteV3Api` (`get_ltp`, `get_market_quote_ohlc`, `get_full_market_quote_v3`) and `MarketQuoteApi` (quote reads only).
  - `InstrumentsApi.search_instrument` (server-side resolution; never download gzipped master files).
  - `FundamentalsApi` (ratios, statements, profile, corporate actions, competitors, shareholdings).
  - `NewsApi.get_news` strictly with `category="instrument_keys"` (never `positions` or `holdings`).
  - `MarketHolidaysAndTimingsApi`, and read-only `OptionsApi` / `MarketApi` market-level analytics if needed.
- **Forbidden Upstox APIs:** `OrderApi`, `OrderApiV3`, `PortfolioApi`, `PostTradeApi`, `UserApi.update_kill_switch`, `WebsocketApi`, `ChargeApi`, `UsStocks*`.
- **Caching, Batching & Rate-Limit Efficiency (per `.agents/skills/upstox`):**
  - Reuse a single configured `upstox_client.ApiClient` instance (following `.agents/skills/upstox/scripts/upstox_helpers.py` `get_client()` / `unwrap()` patterns) rather than reconstructing clients per call.
  - **Batch comma-separated `instrument_key`s** whenever fetching quotes (`MarketQuoteV3Api.get_ltp`, `get_market_quote_ohlc`, `get_full_market_quote_v3` — up to 500 keys per request) or instrument news (`NewsApi.get_news(category="instrument_keys", ...)`), and check `MarketHolidaysAndTimingsApi.get_market_status(exchange="NSE")` to avoid redundant quote refreshes when NSE is closed.
  - Respect Upstox standard rate limits (`50/sec`, `500/min`, `2000/30min`) with local SQLite TTL caching (`~5–15 min` quotes, `24h` daily candles/fundamentals), exponential backoff on `429` (`UDAPI10005`), and immediate cooldown + fallback on `401` (`UDAPI100050`).
  - When `UPSTOX_ACCESS_TOKEN` is missing, expired (`401`), or rate-limited (`429`), automatically fall back to local cached snapshots and `yfinance` (NSE `.NS` tickers), tagging `QuantSnapshot.source` truthfully (`upstox`, `yfinance`, or `cache`).

## 5. Skill Router & Boundaries

Route work directly to the relevant global (`~/.agents/skills/`) and project (`.agents/skills/`) skills before acting:

| When working on... | Activate these skills |
|---|---|
| Planning, spec, constraints | `using-agent-skills`, `spec-driven-development`, `constraint-driven-development`, `planning-and-task-breakdown` |
| Upstox SDK data / search / errors | `upstox` (`.agents/skills/upstox`) — **read-only APIs only**; ignore order/GTT/portfolio/kill-switch/WebSocket sections |
| Library / SDK / API docs | `source-driven-development` (verify exact signatures before coding from memory) |
| Backend slices & schemas | `incremental-implementation`, `test-driven-development`, `api-and-interface-design` |
| React / Tailwind UI & polish | `frontend-ui-engineering`, `better-ui`, `browser-testing-with-devtools` |
| Sanitizer, secrets, untrusted input | `security-and-hardening`, `doubt-driven-development` |
| Latency, caching, LLM cost | `performance-optimization`, `observability-and-instrumentation` |
| Bugs, test failures, build errors | `debugging-and-error-recovery` |
| Pre-merge review & cleanup | `code-review-and-quality`, `code-simplification`, `ponytail` |
| Commits, branches, worktrees | `git-workflow-and-versioning` |
| Docs, deploy & Round 1/2 launch | `documentation-and-adrs`, `shipping-and-launch` |

- **Engineering Quality Floor:**
  - Python `>=3.13` (`pyproject.toml`), Pydantic v2 schemas, strict type hints.
  - No unimplemented stubs in shipped code, no silencing linters/type-checkers without justification, and no deleting or weakening tests to pass checks.
  - Every unit of logic requires offline deterministic `pytest` coverage before moving forward.
  - Declare all LLM models/providers, market-data sources, and AI coding assistants used in `README.md`, and comply with each data provider's terms of use.

## 6. Git, Branching & Worktree Conventions

Solo-developer repo (`main` must remain buildable, tested, and deployable at all times for Round 1 & Round 2):

- **Commit cadence (Save Point Pattern):** Follow `Implement -> Test -> Verify -> Commit` after every passing vertical task/slice (`~100–300` lines per logical commit). Never bundle unrelated refactors, formatting-only diffs, or unverified code into one giant commit.
- **Conventional commit format:** `<type>: <imperative summary>` (`feat`, `fix`, `refactor`, `test`, `docs`, `chore`), explaining *why* in the body when non-obvious.
- **Branching & worktrees:** Use short-lived branches (`feat/<slice>`, `fix/<issue>`, `chore/<topic>`) when building multi-step or risky changes, merging cleanly back into `main` once tests pass. Use `git worktree add ../veritas-<slice> <branch>` whenever subagents work in parallel (e.g., frontend UI alongside backend API) to avoid workspace collisions, then remove the worktree after merging.
- **Pre-commit hygiene:** Inspect `git diff --staged`, verify zero secrets/tokens (`UPSTOX_ACCESS_TOKEN`, `GROQ_API_KEY`) appear in diffs, keep `.env`, `*.sqlite`, `node_modules/`, and build artifacts (`frontend/dist/`) untracked via `.gitignore`, and run `pytest` / lint / build checks before committing.
