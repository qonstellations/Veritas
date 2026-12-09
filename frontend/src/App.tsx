import { useCallback, useEffect, useState } from 'react'
import { Moon, ShieldAlert, Sun } from 'lucide-react'
import {
  getWatchlist,
  rebalancePortfolio,
  runResearch,
  runShock,
  runSimulation,
  searchInstruments,
} from './api/client'
import { EquityCurveChart } from './components/EquityCurveChart'
import { InspectorDrawer } from './components/InspectorDrawer'
import { LandingPage } from './components/LandingPage'
import { PortfolioView } from './components/PortfolioView'
import { ShockModal } from './components/ShockModal'
import { TooltipTerm } from './components/TooltipTerm'
import type {
  PaperAllocation,
  ResearchRunResult,
  ShockDiffResult,
  ShockInputPayload,
  SimulationResult,
  ThemeMode,
  WatchlistInstrument,
} from './types/veritas'

type RouteView = 'landing' | 'dashboard'
type DashboardTab = 'results' | 'portfolio'

function readInitialRoute(): RouteView {
  return window.location.pathname.startsWith('/dashboard') ? 'dashboard' : 'landing'
}

export function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => {
    const saved = window.localStorage.getItem('veritas_theme')
    return saved === 'dark' ? 'dark' : 'light'
  })
  const [route, setRoute] = useState<RouteView>(readInitialRoute)
  const [dashTab, setDashTab] = useState<DashboardTab>('results')

  const [watchlist, setWatchlist] = useState<WatchlistInstrument[]>([])
  const [selectedTicker, setSelectedTicker] = useState('HDFCBANK')
  const [searchQuery, setSearchQuery] = useState('')
  const [asOf, setAsOf] = useState('2026-12-08')

  const [runsByTicker, setRunsByTicker] = useState<Record<string, ResearchRunResult>>({})
  const [inspectorRun, setInspectorRun] = useState<ResearchRunResult | null>(null)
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
  }, [])

  useEffect(() => {
    getWatchlist()
      .then((list) => {
        setWatchlist(list)
        if (list.length > 0) setSelectedTicker(list[0].ticker)
      })
      .catch((err) => setErrorBanner(err instanceof Error ? err.message : 'Failed to load watchlist'))

    runSimulation({
      ticker: 'HDFCBANK',
      start_date: '2026-09-15',
      end_date: '2026-12-08',
      step_days: 7,
    })
      .then(setSimulation)
      .catch(() => {
        // Optional initial simulation load; surface errors on explicit user runs.
      })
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
      const result = await runResearch({ ticker: tickerToRun, as_of: asOf, horizon_weeks: 4 })
      setRunsByTicker((prev) => ({ ...prev, [result.ticker]: result }))
      setAllocation(result.portfolio_allocation)
      setInspectorRun(result)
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
      setAllocation(diff.shocked.portfolio_allocation)
    } catch (err) {
      setShockError(err instanceof Error ? err.message : 'Shock injection failed')
    } finally {
      setShockLoading(false)
    }
  }

  const runList = Object.values(runsByTicker)
  const activeRun = runsByTicker[selectedTicker] ?? runList[0] ?? null
  const cashReserveInr = allocation?.cash_inr ?? 1_000_000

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
                Overview
              </button>
              <button
                type="button"
                onClick={() => {
                  navigate('dashboard')
                  setDashTab('results')
                }}
                className={`rounded-[6px] px-2.5 py-1 text-xs font-medium ${
                  route === 'dashboard' && dashTab === 'results'
                    ? 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                Simulations & Results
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
                Portfolio & Risk
              </button>
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setShockDiff(null)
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
                onClick={() => navigate('dashboard')}
                className="btn-cta px-3.5 py-1.5 text-xs"
              >
                Launch Dashboard
              </button>
            )}
          </div>
        </div>
      </header>

      {route === 'landing' ? (
        <LandingPage
          onLaunchDashboard={() => navigate('dashboard')}
          onOpenShock={() => {
            navigate('dashboard')
            setShockOpen(true)
          }}
        />
      ) : (
        <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
          {/* Active Run Header */}
          <section className="surface-card p-5">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <div className="font-mono-num text-xs uppercase text-[var(--text-muted)]">
                  NSE Adversarial Research Terminal
                </div>
                <h1 className="mt-1 text-2xl font-normal tracking-[-0.02em] text-[var(--text-primary)]">
                  Simulations & Committee Results
                </h1>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Select watchlist equity"
                  value={selectedTicker}
                  onChange={(e) => setSelectedTicker(e.target.value)}
                  className="chip bg-[var(--bg-surface)] px-3 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
                >
                  {watchlist.map((inst) => (
                    <option key={inst.ticker} value={inst.ticker}>
                      {inst.ticker} ({inst.sector})
                    </option>
                  ))}
                </select>
                <div className="flex items-center gap-1">
                  <input
                    type="text"
                    aria-label="Search NSE symbol"
                    placeholder="Search NSE symbol…"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && handleSearch()}
                    className="chip w-36 bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                  />
                  <button type="button" onClick={handleSearch} className="btn-ghost px-2.5 py-1.5 text-xs">
                    Find
                  </button>
                </div>
                <input
                  type="date"
                  aria-label="As-of date"
                  value={asOf}
                  onChange={(e) => setAsOf(e.target.value)}
                  className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
                />
                <button
                  type="button"
                  disabled={loadingRun}
                  onClick={() => handleRunResearch(selectedTicker)}
                  className="btn-cta px-4 py-1.5 text-xs disabled:opacity-50"
                >
                  {loadingRun ? 'Running Committee…' : 'Run Research'}
                </button>
              </div>
            </div>
          </section>

          {errorBanner && (
            <div className="subtle-card p-3.5 text-xs text-[var(--state-neg)]">{errorBanner}</div>
          )}

          {/* 4 Flat KPI Tiles */}
          <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="surface-card p-4">
              <div className="text-xs text-[var(--text-muted)]">Paper Return (Window)</div>
              <div
                className={`mt-1.5 font-mono-num text-2xl ${
                  (simulation?.portfolio_return_pct ?? 0) >= 0
                    ? 'text-[var(--state-pos)]'
                    : 'text-[var(--state-neg)]'
                }`}
              >
                {simulation
                  ? `${simulation.portfolio_return_pct >= 0 ? '+' : ''}${simulation.portfolio_return_pct.toFixed(2)}%`
                  : '—'}
              </div>
            </div>

            <div className="surface-card p-4">
              <div className="text-xs text-[var(--text-muted)]">
                <TooltipTerm
                  label="vs. Nifty 50"
                  explanation="Simulated paper portfolio return minus Nifty 50 benchmark return over the same dates."
                />
              </div>
              <div
                className={`mt-1.5 font-mono-num text-2xl ${
                  (simulation?.excess_return_pct ?? 0) >= 0
                    ? 'text-[var(--state-pos)]'
                    : 'text-[var(--state-neg)]'
                }`}
              >
                {simulation
                  ? `${simulation.excess_return_pct >= 0 ? '+' : ''}${simulation.excess_return_pct.toFixed(2)}%`
                  : '—'}
              </div>
            </div>

            <div className="surface-card p-4">
              <div className="text-xs text-[var(--text-muted)]">Cash Reserve</div>
              <div className="mt-1.5 font-mono-num text-2xl text-[var(--text-primary)]">
                ₹{cashReserveInr.toLocaleString('en-IN')}
              </div>
            </div>

            <div className="surface-card p-4">
              <div className="text-xs text-[var(--text-muted)]">
                <TooltipTerm
                  label="Guardrail Status"
                  explanation="Live programmatic check across citation integrity, 20%/35%/10% risk caps, and NO_TRADE gates."
                />
              </div>
              <div className="mt-1.5 font-mono-num text-2xl text-[var(--state-pos)]">
                {activeRun
                  ? activeRun.citation_report.passed
                    ? 'VERIFIED'
                    : 'FLAGGED'
                  : 'READY'}
              </div>
            </div>
          </section>

          {dashTab === 'results' ? (
            <>
              {simulation && (
                <EquityCurveChart points={simulation.points} ticker={simulation.ticker} />
              )}

              {/* Ruled Simulation & Research Results Table */}
              <section className="surface-card overflow-hidden">
                <div className="flex items-center justify-between hairline-b px-5 py-3.5">
                  <div>
                    <h2 className="text-sm font-medium text-[var(--text-primary)]">
                      Simulation & Committee Results
                    </h2>
                    <p className="text-xs text-[var(--text-muted)]">
                      Click any evaluated row to open the Verdict, Debate & Evidence inspector drawer.
                    </p>
                  </div>
                  <span className="font-mono-num text-xs text-[var(--text-muted)]">
                    {runList.length} EVALUATED
                  </span>
                </div>

                {runList.length === 0 ? (
                  <div className="px-6 py-12 text-center text-sm text-[var(--text-muted)]">
                    Select an NSE equity above and click <strong>Run Research</strong> to evaluate
                    the 4-agent committee, or open <strong>Inject Shock</strong> to stress-test
                    manipulation resistance live.
                  </div>
                ) : (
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
                              onClick={() => setInspectorRun(run)}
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
                )}
              </section>
            </>
          ) : (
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

      <InspectorDrawer run={inspectorRun} onClose={() => setInspectorRun(null)} />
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
