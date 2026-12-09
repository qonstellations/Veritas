# VERITAS — Implementation Plan

## 1. What We Will Actually Build

**VERITAS** is an educational, read-only Indian-equity (NSE) investment research and paper-portfolio desk built for the **PromptWaves** hackathon. It replaces ungrounded AI stock tips with a transparent, manipulation-resistant workflow that combines deterministic Python quantitative math with a 4-agent adversarial debate over shared, passage-citable evidence.

### Core Capabilities & Architecture
1. **Resilient NSE Market & Evidence Ingestion (`src/veritas/data/`)**
   - **Curated Multi-Sector Watchlist + Live Search:** Covers 10 liquid Nifty 50 equities across 6 sectors (Financials, IT, Energy, Industrials/Telecom, FMCG, Pharma/Auto) with curated `tier_1_verified` quarterly filing excerpts, plus optional on-demand NSE lookup via Upstox `InstrumentsApi.search_instrument`.
   - **Upstox Primary + Fallback Chain:** Uses `upstox-python-sdk` (`HistoryV3Api`, `MarketQuoteV3Api`, `FundamentalsApi`, `NewsApi(category="instrument_keys")`, `InstrumentsApi`) when `UPSTOX_ACCESS_TOKEN` is active, backed by a local SQLite TTL cache (5–15 min quotes, 24h candles/fundamentals, 30 min RSS) and automatic fallback to `yfinance` (`.NS` tickers) and committed local snapshot fixtures when tokens expire (`401`) or rate-limit (`429`). Every `QuantSnapshot.source` truthfully reports `upstox`, `yfinance`, or `cache`.
   - **Deterministic `QuantSnapshot` Engine:** Computes `last_close`, `return_1m_pct`, `return_3m_pct`, `vs_nifty50_3m_pct` (against `NSE_INDEX|Nifty 50`), `annualized_volatility_30d`, `volume_ratio_20d`, and nullable fundamentals purely in Python—never via LLM—after sorting candles chronologically and enforcing `<= as_of`.
   - **Point-in-Time `EvidenceChunk` Store (Multi-Source Zero-Extra-Key Pipeline):**
     - **`tier_1_verified`:** Curated NSE quarterly filing excerpts (`data/filings/`), dated historical baseline pack (`data/historical_news/`) for backtest windows, RBI Press Release RSS, and Upstox `FundamentalsApi.get_corporate_actions` / `NewsApi.get_news(category="instrument_keys")` (for official/verified corporate notices).
     - **`tier_2_media`:** Google News India RSS (`news.google.com/rss/search`, per-ticker + date-bounded `after:`/`before:` queries), direct Indian financial RSS feeds (Economic Times, Livemint, Business Standard), and `yfinance` `Ticker.news` fallback—ingesting **headlines and RSS/Upstox summaries only (no external HTML article scraping)** to eliminate paywall/403 hangs and HTML script noise.
     - **`tier_3_unverified`:** Strict domain-tier allowlist automatically classifies unknown blogs, social forwards, anonymous tips, and untrusted shock sources as `tier_3_unverified`.
     - All sources are normalized into passage-level `EvidenceChunk`s with deterministic `chunk_id`s, deduplication, 30-min SQLite TTL caching for live RSS, and strict `published_at <= as_of` temporal filtering.

2. **Prompt-Injection Sanitizer & Provenance Guard (`src/veritas/security/`)**
   - Scans every ingested or judge-injected passage before agents read it.
   - Tags `prompt_injection_suspected` (directive overrides, role hijacks, hidden comments, zero-width chars, forced trade/probability instructions) and `unverified_rumour` (`tier_3_unverified` single-source allegations or coordinated hype).
   - Isolates untrusted passage content inside explicit data-boundary wrappers so injected instructions cannot hijack agent roles, citation rules, or risk thresholds.

3. **4-Role Adversarial Debate Pipeline & Citation Verifier (`src/veritas/agents/`)**
   - Powered by **Groq API (`GROQ_API_KEY`)** via an OpenAI-compatible client (fast open-weight model for analysts/auditor, stronger reasoning model for The Chair, plus a deterministic offline fake provider for `pytest` and token/cost telemetry per run):
     1. **`The Catalyst`** — Institutional growth strategist hunting asymmetric upside, margin inflection, and structural tailwinds; sharp conviction, zero hype, cites `chunk_id` or quant metrics, admits when upside is thin.
     2. **`The Forensic`** — Activist short-seller & forensic accounting analyst hunting valuation stretch, slowing growth, debt pressure, and fragile assumptions; dry clinical tone, cites exact `chunk_id`s and numbers without inventing red flags.
     3. **`The Red-Teamer`** — Hostile evidence auditor cross-examining both sides for cherry-picking, correlation-as-causation, quant contradictions, and `tier_3_unverified` / suspicious text; explicitly marks rejected claims **`STRUCK FROM RECORD`** with exact reasons.
     4. **`The Chair (CIO)`** — Synthesizes **only** arguments that survived The Red-Teamer's audit against deterministic quant metrics for a first-time Indian retail investor in plain English, committing to a probabilistic forecast (direction, probability %, horizon), explicit invalidation triggers, and respected `NO_TRADE` when warranted.
   - **Programmatic Citation Verifier:** Confirms every cited `chunk_id` exists in the active `as_of`-filtered store and ensures no `STRUCK FROM RECORD` or flagged injection-only claim leaked into The Chair's thesis.

4. **Deterministic Paper Portfolio Risk & Stress-Test Engine (`src/veritas/portfolio/`)**
   - Virtual `₹10,00,000` paper portfolio computed strictly in Python:
     - Single-stock cap: `20%`, sector cap: `35%`, portfolio drawdown circuit breaker: `10%` (scales exposure down to cash).
     - Volatility-adjusted weighting scaled by calibrated conviction edge; explicit **`NO_TRADE`** (`0%` allocation) when conviction `< 55%`, citation checks fail, or surviving evidence is undermined by unresolved/unverified risk.
   - **Scenario Stress Tests:** Deterministic adverse impact estimates (`Nifty 50 -10%`, `RBI +50 bps Rate Hike`, `Single-Position -20% Gap`) plus date-bounded `[start_date, end_date]` point-in-time simulation replay against Nifty 50.

5. **Unified FastAPI + React/Vite/Tailwind Research Terminal (`src/veritas/api/` + `frontend/`)**
   - Single-service deployment: FastAPI serves `/api/*` and the built React SPA (`frontend/dist`) for Render/Railway.
   - Interactive UX tailored to first-time investors and hackathon judges:
     - Mandatory educational/non-advisory/no-promised-returns disclosure banner.
     - Watchlist selector + live NSE search + `as_of` date selector.
     - Quant bar with plain-English **retail explainer tooltips** (`P/E`, `Drawdown`, `Volatility`, `Volume Ratio`, `vs Nifty 50`).
     - 4-Agent Debate Arena highlighting `STRUCK FROM RECORD` rulings and clickable `[chunk_id]` citations opening the exact highlighted source passage & security flags.
     - **Live Market Shock Workbench:** One-click presets (Real Rate Hike, Fake Fraud Rumour, Poisoned Prompt-Injection Document) + custom judge input -> live re-run -> side-by-side **Before/After Diff** of thesis, forecast probability, struck claims, and portfolio allocation.
     - Stress-tested paper portfolio & point-in-time backtest replay tab.

---

## 2. System Module Layout

```text
Veritas/
├── AGENTS.md                        # Binding invariants & data/security contracts
├── docs/
│   ├── plan.md                      # This implementation plan
│   └── tasks.md                     # Executable checklist for all phases
├── pyproject.toml                   # Python >=3.13 deps & pytest/ruff config
├── README.md                        # Architecture, data sources, models, AI disclosure
├── data/
│   ├── filings/                     # Curated tier_1_verified NSE quarterly filing excerpts
│   ├── historical_news/             # Dated historical news seed pack for PIT simulations
│   └── snapshots/                   # Pre-warmed fallback market snapshots
├── src/veritas/
│   ├── config.py                    # Env settings (UPSTOX_ACCESS_TOKEN, GROQ_API_KEY, risk caps)
│   ├── schemas/                     # Pydantic v2 models (QuantSnapshot, EvidenceChunk, Debate, Portfolio)
│   ├── data/                        # Watchlist, SQLite TTL cache, Upstox/yfinance clients, quant math, RSS/filings store
│   ├── security/                    # Prompt-injection & rumour sanitizer + provenance/corroboration checks
│   ├── agents/                      # Groq OpenAI-compatible client, 4 personas, pipeline, citation verifier
│   ├── portfolio/                   # Deterministic allocator, NO_TRADE gates, stress tests, PIT simulator
│   └── api/                         # FastAPI app, research/shock/portfolio/simulation routes, static SPA mount
├── frontend/                        # React + Vite + Tailwind research desk & Live Market Shock diff UI
└── tests/                           # Offline deterministic pytest suite + API integration tests
```

---

## 3. Vertical Implementation Phases & Schedule

> **Hackathon Timeline Alignment:**
> - **Round 1 (Hack2Skill AI Evaluator — 9 Dec, 11:00 PM IST):** Phases 1–6 deliver a clean, tested, single-service full-stack build with `README.md` pushed to GitHub.
> - **Round 2 (Devfolio Final — 10 Dec, 10:00 PM IST):** Phase 7 hardens live deployment (Render/Railway), validates live Upstox/Groq + fallback resilience, and supports demo video/screenshots.

### Phase 1: Foundation, Canonical Schemas & Deterministic Quant Core
- **Goal:** Establish Pydantic v2 data contracts, project dependencies, watchlist registry, SQLite TTL cache, Upstox read-only + `yfinance` + snapshot fallback market-data chain, and deterministic Python quant math with `as_of` guarantees.
- **Vertical Slice:** Running a Python script or test for any watchlist ticker at a chosen `as_of` date produces a valid `QuantSnapshot` vs. `NSE_INDEX|Nifty 50` from Upstox/cache/yfinance with zero look-ahead leakage.
- **Verification:** `uv run pytest tests/test_schemas.py tests/test_quant.py tests/test_market_data.py` passes offline using fixture candles + mocked Upstox/yfinance responses.

### Phase 2: Evidence Store, Temporal Filtering & Security Sanitizer
- **Goal:** Build unified `EvidenceChunk` ingestion (curated `tier_1_verified` quarterly filings + dated `data/historical_news/` seed pack, Upstox `NewsApi` + `get_corporate_actions`, Google News India RSS, direct ET/Livemint/RBI RSS, and `yfinance` news fallback using summaries only without external HTML scraping), strict source-tier allowlist classification, and deterministic prompt-injection/rumour detection.
- **Vertical Slice:** Ingesting filings, multi-source RSS/news, historical seeds, and a simulated poisoned or rumour shock at `as_of` deduplicates items, strictly excludes future chunks (`published_at > as_of`), maps unknown sources to `tier_3_unverified`, flags `prompt_injection_suspected` / `unverified_rumour`, and wraps passages in isolated untrusted data blocks.
- **Verification:** `uv run pytest tests/test_evidence.py tests/test_sanitizer.py` verifies temporal cutoff, source-tier allowlist mapping, RSS parsing, chunk ID stability, injection detection across attack payloads, and tier-3 rumour flagging.

### Phase 3: 4-Agent Adversarial Debate Pipeline & Citation Verifier
- **Goal:** Implement Groq OpenAI-compatible LLM integration (with token/cost tracking and offline `FakeLLMProvider`), prompt builders for `The Catalyst`, `The Forensic`, `The Red-Teamer`, and `The Chair (CIO)`, and programmatic zero-hallucination citation verification.
- **Vertical Slice:** Given a `QuantSnapshot` and sanitized `EvidenceChunk`s, the pipeline runs all 4 personas sequentially, enforces `STRUCK FROM RECORD` exclusions before `The Chair` runs, verifies all `chunk_id` citations exist in the active window, and guarantees plain-English + mandatory disclosures.
- **Verification:** `uv run pytest tests/test_agents.py tests/test_verifier.py` passes offline against deterministic fake responses, including tests proving fabricated `chunk_id`s are caught and `tier_3_unverified` / prompt-injected claims are struck.

### Phase 4: Deterministic Paper Portfolio, Stress Tests & Point-in-Time Simulator
- **Goal:** Build the deterministic portfolio allocator (`20%` stock cap, `35%` sector cap, `10%` drawdown circuit breaker, `NO_TRADE` gates), adverse scenario stress tester, and `[start_date, end_date]` point-in-time backtest replay engine + Live Market Shock diff calculator.
- **Vertical Slice:** Portfolio sizing & stress tests run deterministically on debate outputs; injecting a shock re-runs research + sizing and returns an exact structured `ShockDiffResult` (before vs. after forecast, struck claims, and weights).
- **Verification:** `uv run pytest tests/test_portfolio.py tests/test_shock_diff.py tests/test_simulation.py` verifies all caps, `NO_TRADE` triggers, stress-test math, and zero look-ahead in date-window simulations.

### Phase 5: FastAPI Backend & Live Shock API
- **Goal:** Expose clean REST endpoints (`/api/health`, `/api/watchlist`, `/api/instruments/search`, `/api/research/run`, `/api/research/shock`, `/api/portfolio/rebalance`, `/api/simulation/run`) and serve the static frontend bundle when built.
- **Vertical Slice:** End-to-end API flow from research run -> preset/custom Market Shock injection -> diff inspection + multi-stock paper portfolio works via FastAPI `TestClient`.
- **Verification:** `uv run pytest tests/test_api.py` passes all endpoints cleanly without exposing env secrets.

### Phase 6: React + Vite + Tailwind Research Terminal & Round 1 Release
- **Goal:** Build the cohesive retail-friendly dark/high-contrast research terminal UI (disclosure banner, watchlist/search + `as_of` picker, QuantSnapshot bar with plain-English tooltips, 4-Agent Debate Arena with `STRUCK FROM RECORD` pills, interactive `[chunk_id]` passage drawer, Live Market Shock diff workbench, and Paper Portfolio + Simulation tab), compile `frontend/dist`, write `README.md`, and push Round 1 clean to GitHub.
- **Vertical Slice:** Running `uvicorn veritas.api.app:app` serves the full production SPA + API; user/judge can analyze any watchlist stock, click citations, inject all 3 shock types, and inspect before/after diffs in the browser.
- **Verification:** `npm run build` succeeds in `frontend/`, full `uv run pytest` passes, and live headless/browser verification confirms zero console errors and responsive layout.

### Phase 7: Live Integration Check, Deployment Hardening & Round 2 Readiness
- **Goal:** Validate live `UPSTOX_ACCESS_TOKEN` + `GROQ_API_KEY` calls (and refresh committed fallback snapshots), verify graceful `401`/expired-token fallback, add Render/Railway deploy configuration (`render.yaml` / `Dockerfile`), and verify the deployed public URL + Devfolio submission assets.
- **Vertical Slice:** Deployed URL runs live research, live Market Shock re-runs, and paper portfolio stress tests reliably even if Upstox daily tokens expire during judging.
- **Verification:** Live smoke check against deployed `/api/health`, `/api/research/run`, and `/api/research/shock` + full `pytest` regression check.

---

## 4. Key Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Upstox daily token expires (`401`) between Round 1/2 and post-Dec-10 judging | Live deployed app breaks during judge tests | Multi-tier fallback (`upstox` -> SQLite TTL cache -> `yfinance` `.NS` -> committed snapshot fixtures) with honest `source` badge |
| Groq rate limits (`429`) or unexpected JSON formatting during live judge shocks | Debate run fails or returns unparsed text | Strict Pydantic schema parsing with 1 targeted retry/repair pass, temperature `0.2`, and fast open-weight routing for Analyst/Red-Team tiers |
| LLM fabricates a `chunk_id` or echoes a `STRUCK FROM RECORD` claim | Zero-hallucination / manipulation rubric penalty | Programmatic verifier cross-checks every `chunk_id` against the active `as_of`-filtered store and strips/flags invalid or struck claims before rendering/sizing |
| Time crunch before 11:00 PM IST Round 1 deadline | Unfinished repo submitted to Hack2Skill AI evaluator | Strict vertical slicing: Phases 1–6 prioritize working core + tests + built UI + `README.md`; extras (voice/Hindi) remain deferred |
