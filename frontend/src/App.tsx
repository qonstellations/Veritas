import { useCallback, useEffect, useState } from 'react'
import { AlertCircle, ArrowRight, CheckCircle2, Moon, ShieldAlert, Sun } from 'lucide-react'
import {
  getHealth,
  getWatchlist,
  rebalancePortfolio,
  runResearch,
  runShock,
  runSimulation,
  searchInstruments,
} from './api/client'
import { InspectorDrawer } from './components/InspectorDrawer'
import { LandingPage } from './components/LandingPage'
import { PortfolioView } from './components/PortfolioView'
import { ResearchVerdictPanel } from './components/ResearchVerdictPanel'
import { ShockModal, ShockWorkbench } from './components/ShockModal'
import type {
  HealthStatus,
  PaperAllocation,
  ResearchRunResult,
  ShockDiffResult,
  ShockInputPayload,
  SimulationResult,
  ThemeMode,
  WatchlistInstrument,
} from './types/veritas'

type RouteView = 'landing' | 'dashboard'
type DashboardTab = 'research' | 'shock' | 'portfolio'
type DrawerTab = 'verdict' | 'debate' | 'evidence'

function readInitialRoute(): RouteView {
  return window.location.pathname.startsWith('/dashboard') ? 'dashboard' : 'landing'
}

export function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => {
    const saved = window.localStorage.getItem('veritas_theme')
    return saved === 'dark' ? 'dark' : 'light'
  })
  const [route, setRoute] = useState<RouteView>(readInitialRoute)
  const [dashTab, setDashTab] = useState<DashboardTab>('research')

  const [health, setHealth] = useState<HealthStatus | null>(null)
  const [watchlist, setWatchlist] = useState<WatchlistInstrument[]>([])
  const [selectedTicker, setSelectedTicker] = useState('HDFCBANK')
  const [searchQuery, setSearchQuery] = useState('')
  const [asOf, setAsOf] = useState('2026-12-08')
  const [horizonWeeks, setHorizonWeeks] = useState(4)

  const [runsByTicker, setRunsByTicker] = useState<Record<string, ResearchRunResult>>({})
  const [inspectorState, setInspectorState] = useState<{
    run: ResearchRunResult
    tab: DrawerTab
    chunkId: string | null
  } | null>(null)

  const [simulation, setSimulation] = useState<SimulationResult | null>(null)
  const [allocation, setAllocation] = useState<PaperAllocation | null>(null)

  const [loadingRun, setLoadingRun] = useState(false)
  const [loadingSim, setLoadingSim] = useState(false)
  const [loadingRebalance, setLoadingRebalance] = useState(false)
  const [errorBanner, setErrorBanner] = useState<string | null>(null)

  const [shockOpen, setShockOpen] = useState(false)
  const [shockLoading, setShockLoading] = useState(false)
  const [shockError, setShockError] = useState<string | null>(null)
  const [shockDiff, setShockDiff] = useState<ShockDiffResult | null>(null)

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme)
    window.localStorage.setItem('veritas_theme', theme)
  }, [theme])

  useEffect(() => {
    const onPop = () => setRoute(readInitialRoute())
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const navigate = useCallback((target: RouteView) => {
    const nextPath = target === 'dashboard' ? '/dashboard' : '/'
    if (window.location.pathname !== nextPath) {
      window.history.pushState(null, '', nextPath)
    }
    setRoute(target)
    window.scrollTo({ top: 0, behavior: 'auto' })
  }, [])

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch(() => {
        // Health status banner will stay omitted if offline.
      })

    getWatchlist()
      .then((list) => {
        setWatchlist(list)
        if (list.length > 0) setSelectedTicker(list[0].ticker)
      })
      .catch((err) => setErrorBanner(err instanceof Error ? err.message : 'Failed to load watchlist'))
  }, [])

  const handleSearch = async () => {
    if (!searchQuery.trim()) return
    try {
      const hits = await searchInstruments(searchQuery.trim())
      if (hits.length > 0) {
        setSelectedTicker(hits[0].ticker)
        setWatchlist((prev) => {
          const seen = new Set(prev.map((i) => i.ticker))
          const merged = [...prev]
          for (const h of hits) {
            if (!seen.has(h.ticker)) {
              merged.push(h)
              seen.add(h.ticker)
            }
          }
          return merged
        })
      }
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Instrument search failed')
    }
  }

  const handleRunResearch = async (tickerToRun: string) => {
    setLoadingRun(true)
    setErrorBanner(null)
    try {
      const result = await runResearch({
        ticker: tickerToRun,
        as_of: asOf,
        horizon_weeks: horizonWeeks,
      })
      setRunsByTicker((prev) => ({ ...prev, [result.ticker]: result }))
      setAllocation(result.portfolio_allocation)
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Research run failed')
    } finally {
      setLoadingRun(false)
    }
  }

  const handleRunSimulation = async (
    ticker: string,
    startDate: string,
    endDate: string,
    stepDays: number,
  ) => {
    setLoadingSim(true)
    setErrorBanner(null)
    try {
      const sim = await runSimulation({
        ticker,
        start_date: startDate,
        end_date: endDate,
        step_days: stepDays,
      })
      setSimulation(sim)
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Simulation failed')
    } finally {
      setLoadingSim(false)
    }
  }

  const handleRebalance = async (tickers: string[]) => {
    setLoadingRebalance(true)
    setErrorBanner(null)
    try {
      const alloc = await rebalancePortfolio({ tickers, as_of: asOf })
      setAllocation(alloc)
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Portfolio rebalance failed')
    } finally {
      setLoadingRebalance(false)
    }
  }

  const handleSubmitShock = async (
    ticker: string,
    baselineRunId: string | null,
    shock: ShockInputPayload,
  ) => {
    setShockLoading(true)
    setShockError(null)
    try {
      const diff = await runShock({
        baseline_run_id: baselineRunId,
        ticker: baselineRunId ? null : ticker,
        as_of: asOf,
        shock,
      })
      setShockDiff(diff)
      setRunsByTicker((prev) => ({ ...prev, [diff.shocked.ticker]: diff.shocked }))
      setSelectedTicker(diff.shocked.ticker)
      setAllocation(diff.shocked.portfolio_allocation)
    } catch (err) {
      setShockError(err instanceof Error ? err.message : 'Shock injection failed')
    } finally {
      setShockLoading(false)
    }
  }

  const runList = Object.values(runsByTicker)
  const activeRun = runsByTicker[selectedTicker] ?? null
  const selectedInstrument = watchlist.find((w) => w.ticker === selectedTicker) ?? null

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {/* Top Bar */}
      <header className="sticky top-0 z-30 hairline-b bg-[var(--bg-canvas)]">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-6 py-3">
          <div className="flex items-center gap-6">
            <button
              type="button"
              onClick={() => navigate('landing')}
              className="text-base font-medium tracking-tight text-[var(--text-primary)]"
            >
              veritas
            </button>
            <nav className="hidden items-center gap-1 sm:flex" aria-label="Primary">
              <button
                type="button"
                onClick={() => navigate('landing')}
                className={`rounded-[6px] px-2.5 py-1 text-xs font-medium ${
                  route === 'landing'
                    ? 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                How It Works
              </button>
              <button
                type="button"
                onClick={() => {
                  navigate('dashboard')
                  setDashTab('research')
                }}
                className={`rounded-[6px] px-2.5 py-1 text-xs font-medium ${
                  route === 'dashboard' && dashTab === 'research'
                    ? 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                Research a Stock
              </button>
              <button
                type="button"
                onClick={() => {
                  navigate('dashboard')
                  setDashTab('shock')
                }}
                className={`rounded-[6px] px-2.5 py-1 text-xs font-medium ${
                  route === 'dashboard' && dashTab === 'shock'
                    ? 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                Shock Tester
              </button>
              <button
                type="button"
                onClick={() => {
                  navigate('dashboard')
                  setDashTab('portfolio')
                }}
                className={`rounded-[6px] px-2.5 py-1 text-xs font-medium ${
                  route === 'dashboard' && dashTab === 'portfolio'
                    ? 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                Paper Portfolio &amp; History
              </button>
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setShockError(null)
                setShockOpen(true)
              }}
              className="btn-ghost inline-flex items-center gap-1.5 px-3 py-1.5 text-xs"
            >
              <ShieldAlert className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>Inject Shock</span>
            </button>

            <button
              type="button"
              aria-label={`Switch to ${theme === 'light' ? 'AMOLED dark' : 'Warm Paper light'} theme`}
              onClick={() => setTheme((prev) => (prev === 'light' ? 'dark' : 'light'))}
              className="btn-ghost p-1.5"
            >
              {theme === 'light' ? (
                <Moon className="h-4 w-4" strokeWidth={1.75} />
              ) : (
                <Sun className="h-4 w-4" strokeWidth={1.75} />
              )}
            </button>

            {route === 'landing' && (
              <button
                type="button"
                onClick={() => {
                  setDashTab('research')
                  navigate('dashboard')
                }}
                className="btn-cta px-3.5 py-1.5 text-xs"
              >
                Open Desk
              </button>
            )}
          </div>
        </div>
      </header>

      {route === 'landing' ? (
        <LandingPage
          onLaunchDashboard={() => {
            setDashTab('research')
            navigate('dashboard')
          }}
          onOpenShock={() => {
            setDashTab('shock')
            navigate('dashboard')
          }}
          onOpenPortfolio={() => {
            setDashTab('portfolio')
            navigate('dashboard')
          }}
        />
      ) : (
        <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
          {/* Mobile Tab Bar */}
          <div className="flex gap-1.5 overflow-x-auto sm:hidden">
            {(
              [
                ['research', 'Research a Stock'],
                ['shock', 'Shock Tester'],
                ['portfolio', 'Paper Portfolio'],
              ] as [DashboardTab, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setDashTab(key)}
                className={`chip px-3 py-1.5 text-xs font-medium ${
                  dashTab === key
                    ? 'bg-[var(--ink-btn-bg)] text-[var(--ink-btn-text)]'
                    : 'bg-[var(--bg-surface)] text-[var(--text-muted)]'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Live LLM & Market Readiness Bar */}
          {health && !health.llm_configured && (
            <div className="surface-card flex flex-wrap items-start gap-3 p-4 text-xs">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--state-neg)]" strokeWidth={1.75} />
              <div>
                <div className="font-medium text-[var(--text-primary)]">
                  Live AI Committee Needs Modular LLM Environment Variables
                </div>
                <p className="mt-0.5 text-[var(--text-muted)]">
                  Set{' '}
                  <span className="font-mono-num text-[var(--text-primary)]">
                    {health.llm_missing_fields.join(', ')}
                  </span>{' '}
                  inside <span className="font-mono-num">.env</span> (works with OpenAI Responses
                  API, Groq, or any local OpenAI-compatible server; no model names are hardcoded),
                  then restart the backend.
                </p>
              </div>
            </div>
          )}

          {errorBanner && (
            <div className="subtle-card p-3.5 text-xs text-[var(--state-neg)]">{errorBanner}</div>
          )}

          {/* TAB 1: RESEARCH A STOCK (Primary First-Time Investor Flow) */}
          {dashTab === 'research' && (
            <div className="space-y-6">
              {/* Step 1: Pick Stock + Ask the Committee */}
              <section className="surface-card p-6">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <div className="font-mono-num text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
                      Step 1 · Choose Any NSE Company
                    </div>
                    <h1 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)]">
                      Ask the 4-Analyst Committee About a Stock
                    </h1>
                    <p className="mt-1 text-xs text-[var(--text-muted)]">
                      Get a plain-English verdict, bull vs. bear debate, fake-rumour filtering, and
                      bounded paper sizing benchmarked against Nifty 50.
                    </p>
                  </div>

                  {health?.llm_configured && (
                    <div className="chip inline-flex items-center gap-1.5 bg-[var(--bg-subtle)] px-2.5 py-1 font-mono-num text-[11px] text-[var(--state-pos)]">
                      <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                      <span>
                        {health.llm_api_mode} · {health.llm_analyst_model} /{' '}
                        {health.llm_chair_model}
                      </span>
                    </div>
                  )}
                </div>

                {/* Quick Watchlist Chips */}
                <div className="mt-5 flex flex-wrap gap-1.5">
                  {watchlist.slice(0, 10).map((inst) => (
                    <button
                      key={inst.ticker}
                      type="button"
                      onClick={() => setSelectedTicker(inst.ticker)}
                      className={`chip px-2.5 py-1 font-mono-num text-xs transition-colors ${
                        selectedTicker === inst.ticker
                          ? 'bg-[var(--ink-btn-bg)] text-[var(--ink-btn-text)]'
                          : 'bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                      }`}
                    >
                      {inst.ticker}
                    </button>
                  ))}
                </div>

                {/* Controls Bar */}
                <div className="mt-4 flex flex-wrap items-center gap-2.5 hairline-t pt-4">
                  <div className="flex items-center gap-1">
                    <input
                      type="text"
                      aria-label="Search NSE symbol"
                      placeholder="Search any NSE symbol…"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
                      className="chip w-44 bg-[var(--bg-surface)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
                    />
                    <button
                      type="button"
                      onClick={handleSearch}
                      className="btn-ghost px-3 py-1.5 text-xs"
                    >
                      Find
                    </button>
                  </div>

                  <label className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
                    <span>Date:</span>
                    <input
                      type="date"
                      aria-label="Research as-of date"
                      value={asOf}
                      onChange={(e) => setAsOf(e.target.value)}
                      className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
                    />
                  </label>

                  <label className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
                    <span>Horizon:</span>
                    <select
                      aria-label="Forecast horizon weeks"
                      value={horizonWeeks}
                      onChange={(e) => setHorizonWeeks(Number(e.target.value))}
                      className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
                    >
                      <option value={2}>2 Weeks</option>
                      <option value={4}>4 Weeks</option>
                      <option value={8}>8 Weeks</option>
                      <option value={12}>12 Weeks</option>
                    </select>
                  </label>

                  <button
                    type="button"
                    disabled={loadingRun}
                    onClick={() => handleRunResearch(selectedTicker)}
                    className="btn-cta ml-auto inline-flex items-center gap-2 px-5 py-2 text-xs disabled:opacity-50"
                  >
                    <span>
                      {loadingRun
                        ? `Debating ${selectedTicker}…`
                        : `Ask the Committee About ${selectedTicker}`}
                    </span>
                    <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                  </button>
                </div>
              </section>

              {/* Step 2: Inline Verdict & Debate OR Guided Pre-Run Preview */}
              {activeRun ? (
                <ResearchVerdictPanel
                  run={activeRun}
                  onOpenEvidence={(chunkId) =>
                    setInspectorState({
                      run: activeRun,
                      tab: chunkId ? 'evidence' : 'verdict',
                      chunkId: chunkId ?? null,
                    })
                  }
                  onOpenShock={() => {
                    setShockError(null)
                    setShockOpen(true)
                  }}
                />
              ) : (
                <section className="surface-card p-6">
                  <div className="flex flex-wrap items-center justify-between gap-2 hairline-b pb-3">
                    <div>
                      <h2 className="text-base font-medium text-[var(--text-primary)]">
                        Ready to analyze {selectedInstrument?.company_name ?? selectedTicker} (
                        {selectedTicker})
                      </h2>
                      <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                        Click <strong>Ask the Committee About {selectedTicker}</strong> above. Here
                        is what happens automatically in ~3–5 seconds:
                      </p>
                    </div>
                    <span className="chip bg-[var(--bg-subtle)] px-2.5 py-1 font-mono-num text-[11px] text-[var(--text-muted)]">
                      Sector: {selectedInstrument?.sector ?? 'NSE Equity'}
                    </span>
                  </div>

                  <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="subtle-card p-4">
                      <div className="font-mono-num text-[11px] text-[var(--text-muted)]">
                        1 · PYTHON MATH
                      </div>
                      <div className="mt-1 text-xs font-medium text-[var(--text-primary)]">
                        Pulls prices, Nifty 50 edge &amp; ratios
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">
                        Strictly locked up to {asOf} using Upstox / fallback candles and filings.
                      </p>
                    </div>
                    <div className="subtle-card p-4">
                      <div className="font-mono-num text-[11px] text-[var(--text-muted)]">
                        2 · BULL VS BEAR
                      </div>
                      <div className="mt-1 text-xs font-medium text-[var(--text-primary)]">
                        Catalyst &amp; Forensic build opposing cases
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">
                        Every statement must cite an exact filing/news chunk ID or quant metric.
                      </p>
                    </div>
                    <div className="subtle-card p-4">
                      <div className="font-mono-num text-[11px] text-[var(--text-muted)]">
                        3 · EVIDENCE AUDIT
                      </div>
                      <div className="mt-1 text-xs font-medium text-[var(--text-primary)]">
                        Red-Teamer blocks unverified hype
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">
                        Weak tips and prompt injections are stamped STRUCK FROM RECORD.
                      </p>
                    </div>
                    <div className="subtle-card p-4">
                      <div className="font-mono-num text-[11px] text-[var(--text-muted)]">
                        4 · CHAIR VERDICT
                      </div>
                      <div className="mt-1 text-xs font-medium text-[var(--text-primary)]">
                        Plain-English forecast &amp; paper size
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">
                        Gives confidence, invalidation triggers, and capped allocation (or
                        NO_TRADE).
                      </p>
                    </div>
                  </div>
                </section>
              )}

              {/* Session Evaluated History Comparison (Only when >= 1 stocks have been analyzed) */}
              {runList.length > 0 && (
                <section className="surface-card overflow-hidden">
                  <div className="flex items-center justify-between hairline-b px-5 py-3.5">
                    <div>
                      <h2 className="text-sm font-medium text-[var(--text-primary)]">
                        Stocks Evaluated This Session
                      </h2>
                      <p className="text-xs text-[var(--text-muted)]">
                        Click a row to inspect that stock&apos;s verdict, debate, and verified
                        citations.
                      </p>
                    </div>
                    <span className="font-mono-num text-xs text-[var(--text-muted)]">
                      {runList.length} EVALUATED
                    </span>
                  </div>

                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-sm">
                      <thead>
                        <tr className="hairline-b bg-[var(--bg-subtle)] text-xs text-[var(--text-muted)]">
                          <th className="px-4 py-2.5 font-medium">Ticker</th>
                          <th className="px-4 py-2.5 text-right font-medium">Last Close</th>
                          <th className="px-4 py-2.5 text-right font-medium">3M vs Nifty</th>
                          <th className="px-4 py-2.5 font-medium">Chair Verdict</th>
                          <th className="px-4 py-2.5 text-right font-medium">Prob.</th>
                          <th className="px-4 py-2.5 text-right font-medium">Paper Weight</th>
                          <th className="px-4 py-2.5 text-right font-medium">Citations</th>
                        </tr>
                      </thead>
                      <tbody>
                        {runList.map((run) => {
                          const pos = run.portfolio_allocation.positions[0]
                          const alpha = run.quant_snapshot.price_metrics.vs_nifty50_3m_pct
                          return (
                            <tr
                              key={run.run_id}
                              onClick={() => {
                                setSelectedTicker(run.ticker)
                                setInspectorState({ run, tab: 'verdict', chunkId: null })
                              }}
                              className="cursor-pointer hairline-b hover:bg-[var(--bg-subtle)]"
                            >
                              <td className="px-4 py-3 font-mono-num font-medium text-[var(--text-primary)]">
                                {run.ticker}
                                <span className="ml-2 text-xs font-normal text-[var(--text-muted)]">
                                  {run.quant_snapshot.sector}
                                </span>
                              </td>
                              <td className="px-4 py-3 text-right font-mono-num">
                                ₹{run.quant_snapshot.price_metrics.last_close.toFixed(2)}
                              </td>
                              <td
                                className={`px-4 py-3 text-right font-mono-num ${
                                  (alpha ?? 0) >= 0
                                    ? 'text-[var(--state-pos)]'
                                    : 'text-[var(--state-neg)]'
                                }`}
                              >
                                {alpha !== null
                                  ? `${alpha >= 0 ? '+' : ''}${alpha.toFixed(2)}%`
                                  : '—'}
                              </td>
                              <td className="px-4 py-3">
                                <span className="chip px-2 py-0.5 font-mono-num text-xs">
                                  {run.chair.direction}
                                </span>
                              </td>
                              <td className="px-4 py-3 text-right font-mono-num">
                                {run.chair.probability_pct}%
                              </td>
                              <td className="px-4 py-3 text-right font-mono-num">
                                {pos && pos.action === 'ALLOCATE'
                                  ? `${(pos.weight * 100).toFixed(2)}%`
                                  : 'NO_TRADE'}
                              </td>
                              <td className="px-4 py-3 text-right font-mono-num">
                                <span
                                  className={
                                    run.citation_report.passed
                                      ? 'text-[var(--state-pos)]'
                                      : 'text-[var(--state-neg)]'
                                  }
                                >
                                  {run.citation_report.citation_accuracy_pct.toFixed(0)}%
                                </span>
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </div>
          )}

          {/* TAB 2: LIVE SHOCK TESTER */}
          {dashTab === 'shock' && (
            <section className="surface-card p-6">
              <div className="hairline-b pb-4">
                <div className="font-mono-num text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
                  Manipulation &amp; News Stress-Test
                </div>
                <h1 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)]">
                  Live Market Shock Tester
                </h1>
              </div>
              <div className="mt-5">
                <ShockWorkbench
                  watchlist={watchlist}
                  defaultTicker={selectedTicker}
                  baselineRunId={activeRun?.ticker === selectedTicker ? activeRun.run_id : null}
                  loading={shockLoading}
                  error={shockError}
                  diff={shockDiff}
                  onSubmitShock={handleSubmitShock}
                />
              </div>
            </section>
          )}

          {/* TAB 3: PAPER PORTFOLIO & HISTORICAL BACKTEST */}
          {dashTab === 'portfolio' && (
            <PortfolioView
              watchlist={watchlist}
              allocation={allocation}
              simulation={simulation}
              loadingRebalance={loadingRebalance}
              loadingSim={loadingSim}
              onRebalance={handleRebalance}
              onRunSimulation={handleRunSimulation}
            />
          )}

          <footer className="hairline-t pt-5 text-xs text-[var(--text-muted)]">
            Educational research only — not SEBI-registered investment advice. No promised or
            guaranteed returns. Paper trading simulation only.
          </footer>
        </main>
      )}

      <InspectorDrawer
        run={inspectorState?.run ?? null}
        initialTab={inspectorState?.tab ?? 'verdict'}
        initialChunkId={inspectorState?.chunkId ?? null}
        onClose={() => setInspectorState(null)}
      />
      <ShockModal
        open={shockOpen}
        watchlist={watchlist}
        defaultTicker={selectedTicker}
        baselineRunId={activeRun?.ticker === selectedTicker ? activeRun.run_id : null}
        loading={shockLoading}
        error={shockError}
        diff={shockDiff}
        onClose={() => setShockOpen(false)}
        onSubmitShock={handleSubmitShock}
      />
    </div>
  )
}

export default App
