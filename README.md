# VERITAS — Autonomous NSE Financial Research & Paper-Portfolio Desk

> **Mandatory Disclosure:** VERITAS is an **educational research tool only**—not SEBI-registered investment advice. It makes **no promised or guaranteed returns**, carries market risk disclosures, and operates strictly as a **paper-trading simulation** (`₹10,00,000` virtual capital) with zero live brokerage execution.

Built for the **PromptWaves** hackathon (`jsmyn.labs`), VERITAS combines deterministic Python quantitative math with a **4-role adversarial AI committee** over shared, passage-citable evidence to deliver plain-English NSE equity theses, manipulation-resistant audit trails, stress-tested paper allocations, and live Market Shock before/after diffs.

---

## Architecture Overview

1. **Deterministic Market & Point-in-Time Data (`src/veritas/data/`)**
   - Curated 10-stock multi-sector Nifty 50 watchlist (`HDFCBANK`, `ICICIBANK`, `TCS`, `INFY`, `RELIANCE`, `LT`, `BHARTIARTL`, `ITC`, `HINDUNILVR`, `SUNPHARMA`) + `NSE_INDEX|Nifty 50` benchmark + on-demand NSE search.
   - Upstox primary (`upstox-python-sdk`, strictly read-only) with SQLite TTL caching, `429` exponential backoff, `401` cooldown, and automatic fallback to `yfinance` (`.NS`) and committed snapshots (`data/snapshots/`).
   - `QuantSnapshot` metrics (`last_close`, `return_1m_pct`, `return_3m_pct`, `vs_nifty50_3m_pct`, `annualized_volatility_30d`, `volume_ratio_20d`, nullable fundamentals) computed 100% deterministically in Python with strict `<= as_of` temporal isolation.
2. **Multi-Source Evidence & Security Sanitizer (`src/veritas/security/`)**
   - Unifies `tier_1_verified` curated NSE filings (`data/filings/`), dated historical baseline news (`data/historical_news/`), Upstox corporate actions & news, RBI Press Releases, Google News India RSS, Economic Times/Livemint RSS, and `yfinance` news summaries.
   - Flags `prompt_injection_suspected` and uncorroborated `tier_3_unverified` `unverified_rumour` passages at ingestion and isolates untrusted text inside escaped XML data wrappers.
3. **4-Role Adversarial Committee & Citation Verifier (`src/veritas/agents/`)**
   - **The Catalyst:** Institutional growth strategist hunting asymmetric upside and structural tailwinds.
   - **The Forensic:** Activist short-seller & forensic analyst hunting valuation stretch, debt pressure, and fragile assumptions.
   - **The Red-Teamer:** Hostile evidence auditor marking uncorroborated or suspicious/injected claims **`STRUCK FROM RECORD`**.
   - **The Chair (CIO):** Plain-English synthesis for first-time Indian retail investors over surviving arguments only, committing to a probabilistic forecast, invalidation triggers, or `NO_TRADE`.
   - Programmatic verifier cross-checks every `[chunk_id]` against the active `as_of`-filtered store.
4. **Deterministic Paper Portfolio & Stress Testing (`src/veritas/portfolio/`)**
   - Enforces `20%` single-stock cap, `35%` sector exposure cap, `10%` drawdown circuit breaker, `55%` conviction floor, `NO_TRADE` gates, and a 3-scenario adverse stress matrix (`Nifty 50 -10%`, `RBI +50 bps`, `Single-Position -20% Gap`).
5. **FastAPI + React/Vite/Tailwind Research Terminal (`src/veritas/api/` + `frontend/`)**
   - Single-service deployment serving `/api/*` and the compiled SPA (`frontend/dist`) with Warm Paper / AMOLED Dark themes, slide-over Verdict/Debate/Evidence inspector, point-in-time simulation replay, and Live Market Shock **Before → After** diff workbench.

---

## Setup & Commands

### Prerequisites
- Python `>=3.13` (`uv` recommended)
- Node.js `>=20` & `npm`

### Environment Variables
Copy `.env.example` to `.env` and set your keys (never commit `.env`):
```bash
UPSTOX_ACCESS_TOKEN="your-read-only-upstox-analytics-token"
GROQ_API_KEY="your-groq-api-key"
```

### Install & Build
```bash
# Backend dependencies
uv sync

# Frontend dependencies & production bundle
cd frontend && npm install && npm run build && cd ..
```

### Run Locally
```bash
uv run uvicorn veritas.api.app:app --host 127.0.0.1 --port 8080
```
Open `http://127.0.0.1:8080` (Landing overview) or `http://127.0.0.1:8080/dashboard` (Research & Simulations terminal).

### Test & Lint
```bash
# Full offline deterministic test suite (122 tests)
uv run pytest

# Backend lint
uv run ruff check src tests

# Frontend type-check & bundle
cd frontend && npm run build
```

---

## Declared Data Sources, Models & AI Attribution

### Market Data & News Sources
- **Upstox Developer API (`upstox-python-sdk`):** Read-only `HistoryV3Api`, `MarketQuoteV3Api`, `InstrumentsApi`, `FundamentalsApi`, `NewsApi` (`category="instrument_keys"`), and `MarketHolidaysAndTimingsApi`. Used strictly in compliance with Upstox personal-use terms; zero live order placement, GTT, holdings/positions, or WebSocket streaming endpoints are used.
- **`yfinance`:** Public market-data fallback (`.NS` equities and `^NSEI` benchmark) when Upstox tokens expire or rate-limit.
- **Indian Financial & Macro RSS (`feedparser`):** Google News India RSS, Economic Times Markets RSS, Livemint Markets RSS, and RBI Press Releases RSS (headlines/summaries only; no external HTML scraping).
- **Curated Local Datasets:** Verified NSE quarterly filing excerpts (`data/filings/watchlist_filings.json`), dated historical baseline news (`data/historical_news/seed_news.json`), and offline fallback snapshots (`data/snapshots/market_snapshots.json`).

### LLM Provider & Models
- **Groq API (`https://api.groq.com/openai/v1` via OpenAI-compatible SDK):**
  - `llama-3.1-8b-instant` (`The Catalyst`, `The Forensic`, `The Red-Teamer`)
  - `llama-3.3-70b-versatile` (`The Chair (CIO)`)

### AI Coding Assistants Used
- **Antigravity (Google DeepMind)** was used as an AI coding assistant during architecture, implementation, and test verification.
