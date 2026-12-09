import { ArrowRight, ShieldCheck } from 'lucide-react'

interface LandingPageProps {
  onLaunchDashboard: () => void
  onOpenShock: () => void
}

const ARCHITECTURE_STEPS = [
  {
    step: '01',
    title: 'Point-in-Time Data',
    body: 'Deterministic NSE price metrics, Nifty 50 alpha, Upstox fundamentals, and multi-source RSS/filings bounded strictly <= as_of.',
  },
  {
    step: '02',
    title: 'Adversarial Committee',
    body: 'The Catalyst and The Forensic build opposing briefs from shared chunk_ids; The Red-Teamer cross-examines both before The Chair decides.',
  },
  {
    step: '03',
    title: 'Manipulation Defense',
    body: 'Prompt injections and uncorroborated tier_3_unverified rumours are flagged at ingestion and explicitly STRUCK FROM RECORD.',
  },
  {
    step: '04',
    title: 'Paper Portfolio Sizing',
    body: 'Python-only position sizing capped at 20% per stock, 35% per sector, 10% drawdown breaker, and respected NO_TRADE gates.',
  },
]

export function LandingPage({ onLaunchDashboard, onOpenShock }: LandingPageProps) {
  return (
    <div className="mx-auto max-w-6xl px-6 py-16 sm:py-24">
      <section className="max-w-3xl">
        <div className="chip inline-flex items-center gap-2 bg-[var(--bg-surface)] px-3 py-1 text-xs text-[var(--text-muted)]">
          <span className="font-mono-num uppercase tracking-wider">
            NSE Educational Research Desk · Paper Trading Only
          </span>
        </div>

        <h1
          className="mt-6 text-4xl font-normal leading-[1.08] tracking-[-0.025em] text-[var(--text-primary)] sm:text-6xl"
        >
          Equity research that cites every claim and catches every trap.
        </h1>

        <p className="mt-6 max-w-2xl text-base leading-relaxed text-[var(--text-muted)] sm:text-lg">
          VERITAS pairs deterministic Python quantitative math with a 4-role adversarial AI
          committee—delivering plain-English theses, verified passage citations, and stress-tested
          paper allocations benchmarked against Nifty 50.
        </p>

        <div className="mt-8 flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={onLaunchDashboard}
            className="btn-cta inline-flex items-center gap-2 px-5 py-2.5 text-sm"
          >
            <span>Launch Dashboard</span>
            <ArrowRight className="h-4 w-4" strokeWidth={1.75} />
          </button>
          <button
            type="button"
            onClick={onOpenShock}
            className="btn-ink inline-flex items-center gap-2 px-5 py-2.5 text-sm"
          >
            <span>Try Live Market Shock</span>
          </button>
        </div>
      </section>

      <section className="mt-20">
        <div className="flex items-baseline justify-between hairline-b pb-3">
          <h2 className="text-sm font-medium text-[var(--text-primary)]">
            How VERITAS reaches a decision
          </h2>
          <span className="font-mono-num text-xs text-[var(--text-muted)]">
            4-STAGE VERIFIED PIPELINE
          </span>
        </div>

        <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {ARCHITECTURE_STEPS.map((item) => (
            <div key={item.step} className="surface-card p-5">
              <div className="font-mono-num text-xs text-[var(--text-muted)]">{item.step}</div>
              <h3 className="mt-3 text-base font-medium text-[var(--text-primary)]">
                {item.title}
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[var(--text-muted)]">{item.body}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="mt-16 surface-card p-6">
        <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
          <div>
            <div className="flex items-center gap-2 text-sm font-medium text-[var(--text-primary)]">
              <ShieldCheck className="h-4 w-4" strokeWidth={1.75} />
              <span>Zero-Hallucination Citations</span>
            </div>
            <p className="mt-1.5 text-sm text-[var(--text-muted)]">
              Every qualitative claim maps to an exact in-window chunk_id; uncited or out-of-window
              references are stripped automatically.
            </p>
          </div>
          <div>
            <div className="text-sm font-medium text-[var(--text-primary)]">
              Deterministic Math Boundary
            </div>
            <p className="mt-1.5 text-sm text-[var(--text-muted)]">
              Returns, 30D volatility, 20D volume ratios, portfolio caps, and 3-scenario stress
              tests execute strictly in Python—never by an LLM.
            </p>
          </div>
          <div>
            <div className="text-sm font-medium text-[var(--text-primary)]">
              Resilient Multi-Tier Data
            </div>
            <p className="mt-1.5 text-sm text-[var(--text-muted)]">
              Upstox SDK primary with SQLite TTL caching, automatic yfinance fallback, and curated
              NSE quarterly filing excerpts.
            </p>
          </div>
        </div>
      </section>

      <footer className="mt-16 hairline-t pt-6 text-xs leading-relaxed text-[var(--text-muted)]">
        <p>
          Educational research only — VERITAS is not SEBI-registered and does not provide
          investment advice. No promised or guaranteed returns. Paper trading simulation only; no
          live brokerage orders or real money are executed.
        </p>
      </footer>
    </div>
  )
}
