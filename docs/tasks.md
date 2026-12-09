# VERITAS — Execution Checklist (`tasks.md`)

> **Rules:** Complete tasks in dependency order using the Skill Router and Git conventions in `AGENTS.md` (§5–§6). Follow `Implement -> Test -> Verify -> Commit` for every task (short-lived branches or `git worktree` when running parallel slices; zero secrets in diffs). Every code task includes deterministic offline `pytest` coverage before moving forward, and tests must never be weakened to pass checks.

---

## Phase 1: Foundation, Canonical Schemas & Deterministic Quant Core

- [ ] **Task 1.1: Package dependencies, settings, and project scaffold**
  - **Description:** Configure `pyproject.toml` dependencies (`fastapi`, `uvicorn`, `pydantic>=2`, `pydantic-settings`, `openai`, `yfinance`, `httpx`, `python-dotenv`, `pytest`, `ruff`, dev tools) while keeping existing `upstox-python-sdk` and `feedparser`, create `src/veritas/config.py`, and initialize package directories (`schemas/`, `data/`, `security/`, `agents/`, `portfolio/`, `api/`, `tests/`).
  - **Acceptance:** Settings load `UPSTOX_ACCESS_TOKEN`, `GROQ_API_KEY`, model names, cache TTLs, and portfolio risk constants from env with safe defaults and never log secrets.
  - **Files:** `pyproject.toml`, `src/veritas/config.py`, `src/veritas/*/__init__.py`
  - **Verify:** `uv sync && uv run python -c "from veritas.config import get_settings; print(get_settings().max_single_position_weight)"`

- [ ] **Task 1.2: Canonical Pydantic v2 schemas (`QuantSnapshot`, `EvidenceChunk`, Debate, Portfolio, Diff)**
  - **Description:** Define strict typed schemas for `QuantSnapshot` (`PriceMetrics`, `Fundamentals`), `EvidenceChunk` (`SourceTier`, `SecurityFlag`), 4-agent structured outputs (`CatalystBrief`, `ForensicBrief`, `RedTeamAudit` with `SURVIVED`/`STRUCK_FROM_RECORD`, `ChairThesis`), `CitationVerificationReport`, `PaperAllocation`, `StressTestResult`, `ResearchRunResult`, and `ShockDiffResult`.
  - **Acceptance:** Schemas enforce exact field names and enum constraints from `AGENTS.md` and serialize cleanly to JSON.
  - **Files:** `src/veritas/schemas/market.py`, `src/veritas/schemas/evidence.py`, `src/veritas/schemas/debate.py`, `src/veritas/schemas/portfolio.py`, `tests/test_schemas.py`
  - **Verify:** `uv run pytest tests/test_schemas.py`

- [ ] **Task 1.3: Watchlist registry, SQLite TTL cache, and Upstox/yfinance market-data client**
  - **Description:** Define the curated 10-stock multi-sector Nifty 50 watchlist + `NSE_INDEX|Nifty 50` benchmark; implement SQLite TTL caching; build read-only Upstox REST wrapper (`HistoryV3Api.get_historical_candle_data1`, `MarketQuoteV3Api`, `InstrumentsApi.search_instrument`, `FundamentalsApi`) with ascending candle sort, `as_of` filtering, and automatic fallback to `yfinance` (`.NS` / `^NSEI`) and local snapshot fixtures on `401`/`429`/missing token.
  - **Acceptance:** No forbidden Upstox APIs imported or called; candles sorted ascending; `source` accurately tagged (`upstox` | `yfinance` | `cache`); fallback triggers automatically on mocked `401`/`429`.
  - **Files:** `src/veritas/data/watchlist.py`, `src/veritas/data/cache.py`, `src/veritas/data/upstox_client.py`, `src/veritas/data/market_data.py`, `data/snapshots/`, `tests/test_market_data.py`
  - **Verify:** `uv run pytest tests/test_market_data.py`

- [ ] **Task 1.4: Deterministic Python `QuantSnapshot` calculator**
  - **Description:** Compute `last_close`, `return_1m_pct`, `return_3m_pct`, `vs_nifty50_3m_pct`, `annualized_volatility_30d`, `volume_ratio_20d`, and `as_of`-bounded `Fundamentals` deterministically from sorted candle series.
  - **Acceptance:** Calculations handle missing/short series cleanly, strictly exclude candles/fundamentals after `as_of`, and match hand-calculated reference fixtures.
  - **Files:** `src/veritas/data/quant.py`, `tests/test_quant.py`
  - **Verify:** `uv run pytest tests/test_quant.py`

### Checkpoint: Phase 1
- [ ] All Phase 1 tests pass offline (`uv run pytest tests/test_schemas.py tests/test_market_data.py tests/test_quant.py`) and no forbidden Upstox SDK APIs exist in codebase (`rg "OrderApi|PortfolioApi|WebsocketApi|update_kill_switch|PostTradeApi" src/` returns empty).

---

## Phase 2: Evidence Store, Temporal Filtering & Security Sanitizer

- [ ] **Task 2.1: Multi-source news/RSS/filing ingestion, source-tier allowlist & dated historical seed pack**
  - **Description:** Create curated quarterly filing excerpts (`tier_1_verified`) in `data/filings/` and dated historical news seed pack in `data/historical_news/` for all 10 watchlist tickers; implement multi-source news ingestion combining Upstox `NewsApi.get_news(category="instrument_keys")` + `FundamentalsApi.get_corporate_actions`, Google News India RSS (`feedparser`, per-ticker + date-bounded), direct Indian financial/macro RSS (Economic Times, Livemint, RBI Press Releases), and `yfinance` `Ticker.news` fallback (summaries/headlines only, no external HTML scraping), with domain-based `source_tier` allowlist classification (`tier_1_verified` | `tier_2_media` | `tier_3_unverified`), 30-min SQLite TTL cache, deduplication, and strict `published_at <= as_of` filtering.
  - **Acceptance:** Every `EvidenceChunk` has deterministic `chunk_id`, allowlist-verified `source_tier`, clean summary/filing text, and strict temporal cutoff (`published_at <= as_of`).
  - **Files:** `data/filings/*.json`, `data/historical_news/*.json`, `src/veritas/data/news_sources.py`, `src/veritas/data/evidence.py`, `tests/test_evidence.py`
  - **Verify:** `uv run pytest tests/test_evidence.py`

- [ ] **Task 2.2: Prompt-injection sanitizer, rumour detector & untrusted-data isolation**
  - **Description:** Implement deterministic security scanner tagging `prompt_injection_suspected` (instruction overrides, role switching, hidden markdown/HTML instructions, zero-width unicode, forced probability/allocation commands) and `unverified_rumour` (`tier_3_unverified` without `tier_1_verified`/`tier_2_media` corroboration or hype/anonymous-tip markers), plus XML data-fence formatting for agent prompts.
  - **Acceptance:** Correctly flags injected shocks and single-source rumours while leaving clean Tier-1/Tier-2 financial filings unflagged; neutralizes raw directive tokens inside isolated wrappers.
  - **Files:** `src/veritas/security/sanitizer.py`, `tests/test_sanitizer.py`
  - **Verify:** `uv run pytest tests/test_sanitizer.py`

### Checkpoint: Phase 2
- [ ] All Phase 1–2 tests pass (`uv run pytest tests/test_schemas.py tests/test_market_data.py tests/test_quant.py tests/test_evidence.py tests/test_sanitizer.py`).

---

## Phase 3: 4-Agent Adversarial Debate Pipeline & Citation Verifier

- [ ] **Task 3.1: Groq OpenAI-compatible LLM client, token/cost tracker & offline test fake**
  - **Description:** Implement `LLMClient` protocol + `GroqLLMClient` (`https://api.groq.com/openai/v1`, `GROQ_API_KEY`, configurable analyst/chair models, JSON-mode structured parsing with 1 schema-repair retry, latency & estimated cost tracking) + `FakeLLMClient` for deterministic offline testing.
  - **Acceptance:** Works cleanly with `FakeLLMClient` offline and handles Groq `429`/timeout errors gracefully without leaking secrets.
  - **Files:** `src/veritas/agents/llm.py`, `tests/test_llm.py`
  - **Verify:** `uv run pytest tests/test_llm.py`

- [ ] **Task 3.2: System prompts & orchestration for The Catalyst, The Forensic, The Red-Teamer, and The Chair (CIO)**
  - **Description:** Encode the 4 exact user-specified personalities with strict isolated untrusted-data blocks and mandatory `chunk_id`/quant citations; wire sequential debate flow so `The Red-Teamer` emits explicit `SURVIVED` / `STRUCK FROM RECORD` rulings and `The Chair (CIO)` only receives surviving arguments + `QuantSnapshot` + mandatory educational/risk disclosures.
  - **Acceptance:** Output contains all 4 structured role briefs, plain-English retail narrative, directional forecast + probability + horizon, invalidation triggers, and educational/no-promised-returns disclosures.
  - **Files:** `src/veritas/agents/prompts.py`, `src/veritas/agents/debate.py`, `tests/test_agents.py`
  - **Verify:** `uv run pytest tests/test_agents.py`

- [ ] **Task 3.3: Programmatic zero-hallucination citation & record-strike verifier**
  - **Description:** Build post-debate deterministic verifier checking that (a) every qualitative `chunk_id` cited by any agent exists in the active `as_of`-filtered `EvidenceChunk` set, (b) `The Chair` never relies on a `STRUCK FROM RECORD` claim or uncorroborated `prompt_injection_suspected` chunk, and (c) computes `citation_accuracy_pct` and strips/flags invalid claims.
  - **Acceptance:** Fabricated, future (`> as_of`), or struck citations are deterministically detected and flagged.
  - **Files:** `src/veritas/agents/verifier.py`, `tests/test_verifier.py`
  - **Verify:** `uv run pytest tests/test_verifier.py`

### Checkpoint: Phase 3
- [ ] Full debate + verification pipeline runs end-to-end offline via `FakeLLMClient` (`uv run pytest tests/test_agents.py tests/test_verifier.py`).

---

## Phase 4: Deterministic Paper Portfolio, Stress Tests & Point-in-Time Simulator

- [ ] **Task 4.1: Risk-bounded paper portfolio allocator & `NO_TRADE` gate**
  - **Description:** Implement deterministic `allocate_position` and `rebalance_portfolio` over virtual `₹10,00,000` capital enforcing max single-position cap (`20%`), max sector cap (`35%`), drawdown circuit breaker (`10%`), inverse-volatility scaling, and automatic `NO_TRADE` when conviction `< 55%`, citation audit fails, or unverified/injected risk remains unresolved.
  - **Acceptance:** No portfolio ever breaches single-stock, sector, or cash limits; weak/contested/rumour-driven cases resolve to `NO_TRADE`.
  - **Files:** `src/veritas/portfolio/allocator.py`, `tests/test_portfolio.py`
  - **Verify:** `uv run pytest tests/test_portfolio.py`

- [ ] **Task 4.2: Deterministic adverse stress tester, point-in-time simulator & Shock diff engine**
  - **Description:** Implement scenario stress tests (`Nifty 50 -10%`, `RBI +50 bps`, `Single-Stock -20% Gap`), date-bounded `[start_date, end_date]` point-in-time replay stepping through `as_of` dates vs. Nifty 50, and `compute_shock_diff(baseline, shocked)` producing crisp deltas across forecast, surviving/struck claims, flags, and paper weights.
  - **Acceptance:** Stress tests, PIT replay (zero look-ahead), and baseline-vs-shock diff match deterministic assertions.
  - **Files:** `src/veritas/portfolio/stress_test.py`, `src/veritas/portfolio/simulator.py`, `src/veritas/agents/shock.py`, `tests/test_stress_and_sim.py`
  - **Verify:** `uv run pytest tests/test_stress_and_sim.py`

### Checkpoint: Phase 4
- [ ] All backend core tests (`data/`, `security/`, `agents/`, `portfolio/`) pass 100% offline (`uv run pytest`).

---

## Phase 5: FastAPI Backend & Live Shock API

- [ ] **Task 5.1: FastAPI application, research/shock/portfolio/simulation routes & static mount**
  - **Description:** Build `src/veritas/api/app.py` with endpoints: `GET /api/health`, `GET /api/watchlist`, `GET /api/instruments/search`, `POST /api/research/run`, `POST /api/research/shock` (presets: `rate_hike`, `fake_fraud_rumour`, `prompt_injection`, plus custom judge shock), `POST /api/portfolio/rebalance`, and `POST /api/simulation/run`; serve built `frontend/dist` when present.
  - **Acceptance:** All routes validate requests/responses via Pydantic, sanitize shock inputs, store recent baseline runs for instant diffing, and handle missing keys gracefully.
  - **Files:** `src/veritas/api/app.py`, `src/veritas/api/service.py`, `tests/test_api.py`
  - **Verify:** `uv run pytest tests/test_api.py`

### Checkpoint: Phase 5
- [ ] Full backend test suite (`uv run pytest`) passes and `uvicorn veritas.api.app:app` serves API health & OpenAPI docs cleanly.

---

## Phase 6: React + Vite + Tailwind Research Terminal & Round 1 Release

- [ ] **Task 6.1: Scaffold React + Vite + Tailwind frontend & API client**
  - **Description:** Initialize `frontend/` with React, TypeScript, Vite, Tailwind CSS, typed API client, mandatory educational/non-advisory/no-promised-returns disclosure header/footer, and responsive dark high-contrast financial terminal layout.
  - **Acceptance:** `npm run build` produces clean static assets in `frontend/dist` served by FastAPI on `/`.
  - **Files:** `frontend/package.json`, `frontend/vite.config.ts`, `frontend/src/api/client.ts`, `frontend/src/App.tsx`
  - **Verify:** `cd frontend && npm run build`

- [ ] **Task 6.2: Quant telemetry bar, retail tooltips, 4-Agent Debate Arena & Citation Drawer**
  - **Description:** Render `QuantSnapshot` cards (with plain-English hover/click explainer tooltips for `P/E`, `Drawdown`, `Annualized Volatility`, `Volume Ratio`, `vs Nifty 50` and data-source badge), 4 distinct persona panels (`The Catalyst`, `The Forensic`, `The Red-Teamer` with `STRUCK FROM RECORD` pills, `The Chair (CIO)` plain-English forecast + invalidation triggers), and clickable `[chunk_id]` citation chips opening the passage drawer with `source_tier` and `security_flags`.
  - **Acceptance:** Clicking any `[chunk_id]` highlights the exact source passage; struck claims and security warnings are visually unmistakable.
  - **Files:** `frontend/src/components/QuantBar.tsx`, `frontend/src/components/DebateArena.tsx`, `frontend/src/components/EvidenceDrawer.tsx`, `frontend/src/components/TooltipTerm.tsx`
  - **Verify:** `cd frontend && npm run build` + local browser inspection against FastAPI server.

- [ ] **Task 6.3: Live Market Shock Diff Workbench, Stress-Tested Paper Portfolio & PIT Simulation Tab**
  - **Description:** Build Live Market Shock panel (preset buttons for RBI Rate Hike / Fake Fraud Rumour / Poisoned Prompt Injection + custom judge text) rendering side-by-side **Before vs. After** diffs (probability shift, direction, newly struck/flagged chunks, allocation delta); add Paper Portfolio tab showing `₹10,00,000` weights, `20%`/`35%` cap bars, `NO_TRADE` state, stress-test matrix, and `[start_date, end_date]` simulation chart vs. Nifty 50.
  - **Acceptance:** Judge can inject any shock live and inspect immediate before/after diffs without reloading the page.
  - **Files:** `frontend/src/components/ShockWorkbench.tsx`, `frontend/src/components/PortfolioPanel.tsx`, `frontend/src/components/SimulationView.tsx`
  - **Verify:** `cd frontend && npm run build` + end-to-end test via FastAPI + Playwright/browser check.

- [ ] **Task 6.4: Comprehensive `README.md` & Round 1 GitHub push (before 11:00 PM IST)**
  - **Description:** Write `README.md` detailing architecture, setup, test commands, **all market-data & news sources** (Upstox Developer API, `yfinance`, Google News India RSS, Economic Times / Livemint / RBI RSS feeds, curated NSE quarterly filing excerpts), **Groq LLM models**, provider terms compliance, and **AI coding assistants used**; run full lint + `pytest` + frontend build check.
  - **Acceptance:** Clean git repo with zero secrets committed, passing `pytest` and `ruff`, built UI, ready for Hack2Skill Round 1 submission.
  - **Files:** `README.md`, `.gitignore`, `.env.example`
  - **Verify:** `uv run pytest && uv run ruff check src tests && cd frontend && npm run build`

### Checkpoint: Phase 6 (Round 1 Gate)
- [ ] Repo passes `pytest`, `ruff`, and `npm run build`, `README.md` includes all required disclosures/attributions, and code is ready for tonight's 11:00 PM IST Hack2Skill push.

---

## Phase 7: Live Integration, Public Deployment & Round 2 Readiness

- [ ] **Task 7.1: Live Upstox + Groq integration verification & snapshot warm-up**
  - **Description:** Verify live `UPSTOX_ACCESS_TOKEN` market pulls (`HistoryV3Api`, `MarketQuoteV3Api`, `FundamentalsApi`, `InstrumentsApi`) and live `GROQ_API_KEY` 4-agent debate + shock runs across watchlist stocks; refresh `data/snapshots/` pre-warmed fallback snapshots; test expired-token fallback path.
  - **Acceptance:** Live run succeeds with `source="upstox"`, and removing/invalidating token smoothly falls back to `yfinance`/`cache` without crashing.
  - **Files:** `scripts/warm_snapshots.py`, `data/snapshots/*.json`
  - **Verify:** Manual live smoke script + `uv run pytest`.

- [ ] **Task 7.2: Render/Railway single-service deployment & Round 2 Devfolio assets**
  - **Description:** Add `Dockerfile` / `render.yaml` / `Procfile` building React SPA + running FastAPI via `uvicorn`; deploy to public URL; verify `/api/health`, `/api/research/run`, `/api/research/shock` (all 3 shock types), and capture screenshots + demo video walkthrough checklist for Devfolio (10 Dec, 10:00 PM IST).
  - **Acceptance:** Public deployed URL responds cleanly with working live shock re-runs, disclosures, and fallback resilience.
  - **Files:** `Dockerfile`, `render.yaml`
  - **Verify:** Live curl/browser checks against deployed URL + final `uv run pytest`.

### Checkpoint: Phase 7 (Round 2 Gate)
- [ ] Public deployed app, GitHub repository, screenshots, and demo video flow are verified end-to-end for final Devfolio submission.
