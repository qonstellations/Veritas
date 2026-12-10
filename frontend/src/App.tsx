import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertCircle, ArrowRight, CheckCircle2, ExternalLink, Info, Moon, Sun } from 'lucide-react'
import {
  ApiQuotaError,
  getDemoPortfolio,
  getHealth,
  getStockOverview,
  getWatchlist,
  rebalancePortfolio,
  runResearch,
  runShock,
  runSimulation,
} from './api/client'
import { AnalysisProgressCard } from './components/AnalysisProgressCard'
import { DateRangePicker } from './components/DateRangePicker'
import { InspectorDrawer } from './components/InspectorDrawer'
import { LandingPage } from './components/LandingPage'
import { PortfolioView } from './components/PortfolioView'
import { QuotaNoticeCard } from './components/QuotaNoticeCard'
import { ResearchVerdictPanel } from './components/ResearchVerdictPanel'
import { ShockModal } from './components/ShockModal'
import { StockOverviewCard } from './components/StockOverviewCard'
import { StockSearchBar } from './components/StockSearchBar'
import { Waves } from './components/Waves'
import type {
  HealthStatus,
  PaperAllocation,
  PortfolioCustomization,
  QuotaErrorPayload,
  ResearchRunResult,
  ShockDiffResult,
  ShockInputPayload,
  SimulationResult,
  StockOverview,
  ThemeMode,
  WatchlistInstrument,
} from './types/veritas'
import {
  cleanTicker,
  daysAgoIsoDate,
  formatAsOfDate,
  formatDateDDMMYYYY,
  formatDirectionShort,
  formatINR,
  formatINRWhole,
  formatPositionAction,
  formatVsNifty,
  getCompanyName,
  todayIsoDate,
} from './utils/displayFormatters'

type RouteView = 'landing' | 'dashboard'
type DashboardTab = 'research' | 'portfolio'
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
  const [selectedTicker, setSelectedTicker] = useState('RELIANCE')
  const [endDate, setEndDate] = useState(() => todayIsoDate())
  const [startDate, setStartDate] = useState(() => daysAgoIsoDate(30))

  // Derive forecast horizon cleanly from the selected Date Window (default 4 weeks for Today/1M)
  const windowDiffDays = Math.round(
    (new Date(endDate).getTime() - new Date(startDate).getTime()) / 86400000,
  )
  const horizonWeeks =
    Number.isFinite(windowDiffDays) && windowDiffDays > 1
      ? Math.max(1, Math.min(52, Math.round(windowDiffDays / 7)))
      : 4

  const [overview, setOverview] = useState<StockOverview | null>(null)
  const [loadingOverview, setLoadingOverview] = useState(false)

  const [runsByTicker, setRunsByTicker] = useState<Record<string, ResearchRunResult>>({})
  const [inspectorState, setInspectorState] = useState<{
    run: ResearchRunResult
    tab: DrawerTab
    chunkId: string | null
  } | null>(null)

  const [simulation, setSimulation] = useState<SimulationResult | null>(null)
  const [allocation, setAllocation] = useState<PaperAllocation | null>(null)
  const [demoAsOf, setDemoAsOf] = useState<string | null>(null)
  const [isDemoAllocation, setIsDemoAllocation] = useState(false)
  const [demoNoticeOpen, setDemoNoticeOpen] = useState(false)
  const demoNoticeRef = useRef<HTMLDivElement>(null)

  const [loadingRun, setLoadingRun] = useState(false)
  const [loadingSim, setLoadingSim] = useState(false)
  const [loadingRebalance, setLoadingRebalance] = useState(false)
  const [errorBanner, setErrorBanner] = useState<string | null>(null)
  const [quotaError, setQuotaError] = useState<QuotaErrorPayload | null>(null)
  const [retryAction, setRetryAction] = useState<(() => void) | null>(null)
  const [analysisQuotaError, setAnalysisQuotaError] = useState<QuotaErrorPayload | null>(null)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const [analysisFailedTicker, setAnalysisFailedTicker] = useState<string | null>(null)

  const [shockOpen, setShockOpen] = useState(false)
  const [shockLoading, setShockLoading] = useState(false)
  const [shockError, setShockError] = useState<string | null>(null)
  const [shockQuotaError, setShockQuotaError] = useState<QuotaErrorPayload | null>(null)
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
        // Silent if server offline
      })

    getWatchlist()
      .then((list) => {
        setWatchlist(list)
        if (list.length > 0 && !list.some((w) => w.ticker === 'RELIANCE')) {
          setSelectedTicker(list[0].ticker)
        }
      })
      .catch((err) => setErrorBanner(err instanceof Error ? err.message : 'Could not load stocks'))

    getDemoPortfolio()
      .then((snap) => {
        if (!snap) return
        setDemoAsOf(snap.as_of)
        setRunsByTicker((prev) => {
          const next = { ...prev }
          for (const run of snap.runs) {
            if (!next[run.ticker]) {
              next[run.ticker] = run
            }
          }
          return next
        })
        setAllocation((prev) => {
          if (prev) return prev
          setIsDemoAllocation(true)
          return snap.allocation
        })
        if (snap.simulation) {
          setSimulation((prev) => prev ?? snap.simulation)
        }
      })
      .catch(() => {
        // Silent if demo snapshot unavailable
      })
  }, [])

  useEffect(() => {
    if (!demoNoticeOpen) return
    const onDocClick = (e: MouseEvent) => {
      if (demoNoticeRef.current && !demoNoticeRef.current.contains(e.target as Node)) {
        setDemoNoticeOpen(false)
      }
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDemoNoticeOpen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    window.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDocClick)
      window.removeEventListener('keydown', onKey)
    }
  }, [demoNoticeOpen])

  // Fetch fast single-call Stock Overview whenever stock or endDate changes on the dashboard
  useEffect(() => {
    if (route !== 'dashboard' || !selectedTicker) return
    let cancelled = false
    setLoadingOverview(true)
    getStockOverview(selectedTicker, endDate)
      .then((ov) => {
        if (!cancelled) setOverview(ov)
      })
      .catch((err) => {
        if (!cancelled) {
          setOverview(null)
          if (err instanceof ApiQuotaError) {
            setQuotaError(err.payload)
            setRetryAction(() => () => {
              setQuotaError(null)
              setLoadingOverview(true)
              getStockOverview(selectedTicker, endDate)
                .then((ov) => setOverview(ov))
                .catch(() => {})
                .finally(() => setLoadingOverview(false))
            })
          }
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingOverview(false)
      })
    return () => {
      cancelled = true
    }
  }, [route, selectedTicker, endDate])

  const selectStock = (nextTicker: string) => {
    if (cleanTicker(nextTicker) !== cleanTicker(selectedTicker)) {
      setAnalysisQuotaError(null)
      setAnalysisError(null)
      setAnalysisFailedTicker(null)
    }
    setSelectedTicker(nextTicker)
  }

  const handleSelectInstrument = (inst: WatchlistInstrument) => {
    selectStock(inst.ticker)
    setWatchlist((prev) => {
      if (prev.some((w) => cleanTicker(w.ticker) === cleanTicker(inst.ticker))) {
        return prev
      }
      return [...prev, inst]
    })
  }

  const handleRunResearch = async (tickerToRun: string) => {
    setLoadingRun(true)
    setErrorBanner(null)
    setQuotaError(null)
    setAnalysisQuotaError(null)
    setAnalysisError(null)
    setAnalysisFailedTicker(null)
    setRetryAction(null)
    setShockDiff(null)
    setShockError(null)
    setShockQuotaError(null)
    try {
      const result = await runResearch({
        ticker: tickerToRun,
        start_date: startDate,
        as_of: endDate,
        horizon_weeks: horizonWeeks,
      })
      setRunsByTicker((prev) => ({ ...prev, [result.ticker]: result }))
      setAllocation(result.portfolio_allocation)
      setIsDemoAllocation(false)
    } catch (err) {
      setAnalysisFailedTicker(tickerToRun)
      if (err instanceof ApiQuotaError) {
        setAnalysisQuotaError(err.payload)
        setRetryAction(() => () => handleRunResearch(tickerToRun))
      } else {
        setAnalysisError(
          err instanceof Error
            ? err.message
            : 'Could not complete the live stock check. Please try again.',
        )
        setRetryAction(() => () => handleRunResearch(tickerToRun))
      }
    } finally {
      setLoadingRun(false)
    }
  }

  const handleRunSimulation = async (
    ticker: string,
    simStart: string,
    simEnd: string,
    stepDays: number,
    capitalInr?: number,
  ) => {
    setLoadingSim(true)
    setErrorBanner(null)
    try {
      const sim = await runSimulation({
        ticker,
        start_date: simStart,
        end_date: simEnd,
        step_days: stepDays,
        initial_capital_inr: capitalInr,
      })
      setSimulation(sim)
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Backtest failed')
    } finally {
      setLoadingSim(false)
    }
  }

  const handleRebalance = async (tickers: string[], config?: PortfolioCustomization) => {
    setLoadingRebalance(true)
    setErrorBanner(null)
    setQuotaError(null)
    setRetryAction(null)
    try {
      const alloc = await rebalancePortfolio({
        tickers,
        as_of: endDate,
        horizon_weeks: horizonWeeks,
        ...(config ?? {}),
      })
      setAllocation(alloc)
      setIsDemoAllocation(false)
    } catch (err) {
      if (err instanceof ApiQuotaError) {
        setQuotaError(err.payload)
        setRetryAction(() => () => handleRebalance(tickers, config))
      } else {
        setErrorBanner(err instanceof Error ? err.message : 'Could not build practice portfolio')
      }
    } finally {
      setLoadingRebalance(false)
    }
  }

  const handleSubmitShock = async (
    _ticker: string,
    baselineRunId: string | null,
    shock: ShockInputPayload,
  ) => {
    if (!baselineRunId) {
      setShockError('Please run a stock report first before testing a breaking news event.')
      return
    }
    setShockLoading(true)
    setShockError(null)
    setShockQuotaError(null)
    try {
      const diff = await runShock({
        baseline_run_id: baselineRunId,
        ticker: null,
        as_of: endDate,
        shock,
      })
      setShockDiff(diff)
      setRunsByTicker((prev) => ({ ...prev, [diff.shocked.ticker]: diff.shocked }))
      setSelectedTicker(diff.shocked.ticker)
      setAllocation(diff.shocked.portfolio_allocation)
      setIsDemoAllocation(false)
    } catch (err) {
      if (err instanceof ApiQuotaError) {
        setShockQuotaError(err.payload)
      } else {
        setShockError(err instanceof Error ? err.message : 'News test failed')
      }
    } finally {
      setShockLoading(false)
    }
  }

  const runList = Object.values(runsByTicker)
  const activeRun = runsByTicker[selectedTicker] ?? null
  const selectedInstrument = watchlist.find((w) => w.ticker === selectedTicker) ?? null
  const activeCompanyName =
    overview?.company_name ?? selectedInstrument?.company_name ?? cleanTicker(selectedTicker)

  const isLight = theme === 'light'

  return (
    <div className="relative min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {/* Continuous full-viewport interactive WebGL2 Waves background */}
      <div className="pointer-events-none fixed inset-0 z-0">
        <Waves
          backgroundColor="transparent"
          lightMode={isLight}
          lineColor={isLight ? '#A8A29E' : '#2E2E2E'}
          accentColor={isLight ? '#1C1917' : '#E4F222'}
          opacity={
            route === 'landing'
              ? isLight
                ? 0.24
                : 0.42
              : isLight
                ? 0.14
                : 0.22
          }
          lineStyle="solid"
          spacing={16}
          lineWidth={1}
          rotation={90}
          amplitude={22}
          scale={1.45}
          twist={0.65}
          speed={0.45}
          mouseInteraction={true}
          mouseRadius={165}
          mouseStrength={0.65}
          bounce={0.35}
          clickRipple={true}
          intro={true}
          fade={0.32}
        />
      </div>

      {/* Top Bar */}
      <header className="sticky top-0 z-30 hairline-b bg-[var(--bg-canvas)]">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-6 py-3 sm:px-8">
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
                  setDashTab('portfolio')
                }}
                className={`rounded-[6px] px-2.5 py-1 text-xs font-medium ${
                  route === 'dashboard' && dashTab === 'portfolio'
                    ? 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                Practice Portfolio
              </button>
            </nav>
          </div>

          <div className="flex items-center gap-2">
            {route === 'dashboard' && (
              <div
                ref={demoNoticeRef}
                className="relative"
                onMouseEnter={() => setDemoNoticeOpen(true)}
                onMouseLeave={() => setDemoNoticeOpen(false)}
              >
                <button
                  type="button"
                  onClick={() => setDemoNoticeOpen((prev) => !prev)}
                  className="chip inline-flex items-center gap-1.5 bg-[var(--bg-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                >
                  <Info className="h-3 w-3" strokeWidth={1.75} />
                  <span>Shared Free-Tier Demo</span>
                </button>
                {demoNoticeOpen && (
                  <div className="surface-card absolute right-0 z-40 mt-2 w-80 p-4 text-xs leading-relaxed">
                    <div className="font-medium text-[var(--text-primary)]">
                      Shared Free-Tier Demo
                    </div>
                    <p className="mt-1.5 text-[var(--text-muted)]">
                      This live demo runs on a shared free-tier AI quota. The sample portfolio is
                      pre-loaded for instant browsing, and live stock or news checks are paced so
                      everyone gets a smooth run. Want unlimited concurrent checks? Self-host VERITAS
                      locally with your own key.
                    </p>
                    <a
                      href={health?.repo_url || 'https://github.com/qonstellations/Veritas'}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-2.5 inline-flex items-center gap-1 font-medium text-[var(--text-primary)] hover:underline"
                    >
                      <span>Self-Host on GitHub</span>
                      <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                    </a>
                  </div>
                )}
              </div>
            )}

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
                Research a Stock
              </button>
            )}
          </div>
        </div>
      </header>

      {route === 'landing' ? (
        <div className="relative z-10">
          <LandingPage
            theme={theme}
            repoUrl={health?.repo_url}
            onLaunchDashboard={() => {
              setDashTab('research')
              navigate('dashboard')
            }}
            onOpenPortfolio={() => {
              setDashTab('portfolio')
              navigate('dashboard')
            }}
          />
        </div>
      ) : (
        <main className="relative z-10 mx-auto max-w-6xl space-y-6 px-6 py-8 sm:px-8">
          {/* Mobile Tab Bar */}
          <div className="flex gap-1.5 overflow-x-auto sm:hidden">
            {(
              [
                ['research', 'Research a Stock'],
                ['portfolio', 'Practice Portfolio'],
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

          {health && !health.llm_configured && (
            <div className="surface-card flex flex-wrap items-start gap-3 p-4 text-xs">
              <AlertCircle
                className="mt-0.5 h-4 w-4 shrink-0 text-[var(--state-neg)]"
                strokeWidth={1.75}
              />
              <div>
                <div className="font-medium text-[var(--text-primary)]">
                  Model settings needed to run new analyses
                </div>
                <p className="mt-0.5 text-[var(--text-muted)]">
                  Add{' '}
                  <span className="font-mono-num text-[var(--text-primary)]">
                    {health.llm_missing_fields.join(', ')}
                  </span>{' '}
                  to your <span className="font-mono-num">.env</span> file and restart the app.
                </p>
              </div>
            </div>
          )}

          {quotaError && (
            <QuotaNoticeCard
              payload={quotaError}
              onRetry={retryAction ?? undefined}
              onBrowseDemo={() => {
                setQuotaError(null)
                setDashTab('portfolio')
              }}
              onDismiss={() => setQuotaError(null)}
            />
          )}

          {errorBanner && !quotaError && (
            <div className="subtle-card p-3.5 text-xs text-[var(--state-neg)]">{errorBanner}</div>
          )}

          {/* TAB 1: RESEARCH A STOCK */}
          {dashTab === 'research' && (
            <div className="space-y-6">
              {/* Prominent Top-Level Search + Quick Watchlist + DD/MM/YYYY Controls */}
              <section className="surface-card p-6">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h1 className="text-xl font-normal tracking-[-0.02em] text-[var(--text-primary)] sm:text-2xl">
                      Research any NSE company
                    </h1>
                    <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                      Inspect live company numbers right away, then run the full fact-checked report.
                    </p>
                  </div>
                  {health?.llm_configured && (
                    <div className="chip inline-flex items-center gap-1.5 bg-[var(--bg-subtle)] px-2.5 py-1 text-[11px] text-[var(--state-pos)]">
                      <CheckCircle2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                      <span>Ready to analyze</span>
                    </div>
                  )}
                </div>

                {/* Elevated Search Bar */}
                <div className="mt-4">
                  <StockSearchBar
                    watchlist={watchlist}
                    selectedTicker={selectedTicker}
                    onSelectInstrument={handleSelectInstrument}
                  />
                </div>

                {/* Popular Stock Pills */}
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {watchlist.slice(0, 10).map((inst) => (
                    <button
                      key={inst.ticker}
                      type="button"
                      onClick={() => selectStock(inst.ticker)}
                      className={`chip px-3 py-1 text-xs transition-colors ${
                        selectedTicker === inst.ticker
                          ? 'bg-[var(--ink-btn-bg)] text-[var(--ink-btn-text)]'
                          : 'bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                      }`}
                    >
                      <span>{inst.company_name}</span>
                      <span className="ml-1.5 font-mono-num text-[10px] opacity-70">
                        {cleanTicker(inst.ticker)}
                      </span>
                    </button>
                  ))}
                </div>

                {/* Date Window & Run CTA */}
                <div className="mt-4 flex flex-wrap items-center justify-between gap-3 hairline-t pt-4">
                  <div className="flex flex-wrap items-center gap-3">
                    <span className="text-xs font-medium uppercase tracking-wider text-[var(--text-primary)]">
                      Analysis Window
                    </span>
                    <DateRangePicker
                      startDate={startDate}
                      endDate={endDate}
                      label="Research date window"
                      prominent
                      onChange={(nextStart, nextEnd) => {
                        setStartDate(nextStart)
                        setEndDate(nextEnd)
                      }}
                    />
                    <span className="font-mono-num text-[11px] text-[var(--text-muted)]">
                      {horizonWeeks}-week forecast horizon
                    </span>
                  </div>

                  <button
                    type="button"
                    disabled={loadingRun}
                    onClick={() => handleRunResearch(selectedTicker)}
                    className="btn-cta ml-auto inline-flex items-center gap-2 px-5 py-2 text-xs disabled:opacity-50"
                  >
                    <span>
                      {loadingRun ? `Analyzing ${activeCompanyName}…` : `Analyze ${activeCompanyName}`}
                    </span>
                    <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                  </button>
                </div>
              </section>

              {/* Instant Persistent Stock Overview Card (Visible before, during, and after) */}
              <StockOverviewCard
                overview={overview}
                quantSnapshot={activeRun?.quant_snapshot ?? null}
                loading={loadingOverview}
                fallbackInstrument={selectedInstrument}
                asOfDate={endDate}
              />

              {/* Gradual Fact-Driven Progress Card while report generates */}
              {loadingRun && (
                <AnalysisProgressCard companyName={activeCompanyName} overview={overview} />
              )}

              {/* Persistent Demo-Limit Notice directly beneath Stock Overview on 503/429 */}
              {!loadingRun &&
                analysisQuotaError &&
                cleanTicker(analysisFailedTicker ?? selectedTicker) ===
                  cleanTicker(selectedTicker) && (
                  <QuotaNoticeCard
                    payload={analysisQuotaError}
                    onRetry={() => handleRunResearch(selectedTicker)}
                    onBrowseDemo={() => {
                      setAnalysisQuotaError(null)
                      setAnalysisFailedTicker(null)
                      setDashTab('portfolio')
                    }}
                    onDismiss={() => {
                      setAnalysisQuotaError(null)
                      setAnalysisFailedTicker(null)
                    }}
                  />
                )}

              {/* Persistent Non-Quota Analysis Error directly beneath Stock Overview */}
              {!loadingRun &&
                !analysisQuotaError &&
                analysisError &&
                cleanTicker(analysisFailedTicker ?? selectedTicker) ===
                  cleanTicker(selectedTicker) && (
                  <section className="surface-card p-6" role="alert">
                    <div className="flex flex-wrap items-start justify-between gap-4">
                      <div className="max-w-2xl space-y-1.5">
                        <div className="flex items-center gap-2">
                          <AlertCircle
                            className="h-4 w-4 shrink-0 text-[var(--state-neg)]"
                            strokeWidth={1.75}
                          />
                          <h3 className="text-base font-medium text-[var(--text-primary)]">
                            Could not finish live analysis for {activeCompanyName}
                          </h3>
                        </div>
                        <p className="text-sm leading-relaxed text-[var(--text-muted)]">
                          {analysisError}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => handleRunResearch(selectedTicker)}
                          className="btn-cta px-3.5 py-2 text-xs"
                        >
                          Try Again
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setAnalysisError(null)
                            setAnalysisFailedTicker(null)
                            setDashTab('portfolio')
                          }}
                          className="btn-ink px-3.5 py-2 text-xs"
                        >
                          View Pre-Loaded Portfolio
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setAnalysisError(null)
                            setAnalysisFailedTicker(null)
                          }}
                          className="btn-ghost px-3 py-2 text-xs"
                        >
                          Dismiss
                        </button>
                      </div>
                    </div>
                  </section>
                )}

              {/* Decision + Probability Hero Verdict & Debate */}
              {!loadingRun &&
                !(
                  (analysisQuotaError || analysisError) &&
                  cleanTicker(analysisFailedTicker ?? selectedTicker) ===
                    cleanTicker(selectedTicker)
                ) &&
                activeRun && (
                <ResearchVerdictPanel
                  run={activeRun}
                  companyName={activeCompanyName}
                  onOpenEvidence={(chunkId) =>
                    setInspectorState({
                      run: activeRun,
                      tab: chunkId ? 'evidence' : 'verdict',
                      chunkId: chunkId ?? null,
                    })
                  }
                  onOpenShock={() => {
                    if (!activeRun) return
                    setShockError(null)
                    if (shockDiff && shockDiff.baseline_run_id !== activeRun.run_id) {
                      setShockDiff(null)
                    }
                    setShockOpen(true)
                  }}
                />
              )}

              {/* Starter Overview Preview (only before first run for this stock) */}
              {!loadingRun &&
                !(
                  (analysisQuotaError || analysisError) &&
                  cleanTicker(analysisFailedTicker ?? selectedTicker) ===
                    cleanTicker(selectedTicker)
                ) &&
                !activeRun && (
                <section className="surface-card p-6">
                  <div className="flex flex-wrap items-center justify-between gap-2 hairline-b pb-3">
                    <div>
                      <h2 className="text-base font-medium text-[var(--text-primary)]">
                        Ready for full verdict on {activeCompanyName}
                      </h2>
                      <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                        Click <strong>Analyze {activeCompanyName}</strong> above to weigh both sides
                        using data {formatAsOfDate(endDate).toLowerCase()}.
                      </p>
                    </div>
                  </div>

                  <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                    <div className="subtle-card p-4">
                      <div className="text-xs font-medium text-[var(--text-muted)]">1 · Facts</div>
                      <div className="mt-1 text-xs font-medium text-[var(--text-primary)]">
                        The Numbers
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">
                        Reviews price trend vs. Nifty 50, sales growth, and official filings.
                      </p>
                    </div>
                    <div className="subtle-card p-4">
                      <div className="text-xs font-medium text-[var(--text-muted)]">
                        2 · Both Sides
                      </div>
                      <div className="mt-1 text-xs font-medium text-[var(--text-primary)]">
                        Buy vs. Skip Arguments
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">
                        Builds both the growth case and the risk case with linked sources.
                      </p>
                    </div>
                    <div className="subtle-card p-4">
                      <div className="text-xs font-medium text-[var(--text-muted)]">
                        3 · Fact-Check
                      </div>
                      <div className="mt-1 text-xs font-medium text-[var(--text-primary)]">
                        Ignore Rumours &amp; Traps
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">
                        Throws out unverified tips or articles trying to manipulate the call.
                      </p>
                    </div>
                    <div className="subtle-card p-4">
                      <div className="text-xs font-medium text-[var(--text-muted)]">
                        4 · Decision &amp; Odds
                      </div>
                      <div className="mt-1 text-xs font-medium text-[var(--text-primary)]">
                        Clear Answer &amp; Sizing
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">
                        Shows exact probability %, what proves it wrong, and safe practice size.
                      </p>
                    </div>
                  </div>
                </section>
              )}

              {/* Session Comparison Table */}
              {runList.length > 0 && (
                <section className="surface-card overflow-hidden">
                  <div className="flex flex-wrap items-center justify-between gap-2 hairline-b px-5 py-3.5">
                    <div>
                      <h2 className="text-sm font-medium text-[var(--text-primary)]">
                        Stocks Checked Today
                      </h2>
                      <p className="text-xs text-[var(--text-muted)]">
                        Click any row to open full details and original source links.
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {demoAsOf && (
                        <span className="chip bg-[var(--bg-subtle)] px-2.5 py-0.5 text-[11px] text-[var(--text-muted)]">
                          Pre-loaded Demo Portfolio · Updated {formatDateDDMMYYYY(demoAsOf)}
                        </span>
                      )}
                      <span className="text-xs text-[var(--text-muted)]">
                        {runList.length} checked
                      </span>
                    </div>
                  </div>

                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-sm">
                      <thead>
                        <tr className="hairline-b bg-[var(--bg-subtle)] text-xs text-[var(--text-muted)]">
                          <th className="px-4 py-2.5 font-medium">Company</th>
                          <th className="px-4 py-2.5 text-right font-medium">Share Price</th>
                          <th className="px-4 py-2.5 font-medium">vs. Nifty 50</th>
                          <th className="px-4 py-2.5 font-medium">Verdict</th>
                          <th className="px-4 py-2.5 text-right font-medium">Odds</th>
                          <th className="px-4 py-2.5 text-right font-medium">Practice Size</th>
                          <th className="px-4 py-2.5 text-right font-medium">Sources Verified</th>
                        </tr>
                      </thead>
                      <tbody>
                        {runList.map((run) => {
                          const pos = run.portfolio_allocation.positions[0]
                          const alpha = run.quant_snapshot.price_metrics.vs_nifty50_3m_pct
                          const name = getCompanyName(run.ticker, watchlist)
                          return (
                            <tr
                              key={run.run_id}
                              onClick={() => {
                                setSelectedTicker(run.ticker)
                                setInspectorState({ run, tab: 'verdict', chunkId: null })
                              }}
                              className="cursor-pointer hairline-b hover:bg-[var(--bg-subtle)]"
                            >
                              <td className="px-4 py-3 font-medium text-[var(--text-primary)]">
                                <span>{name}</span>
                                <span className="ml-2 font-mono-num text-xs font-normal text-[var(--text-muted)]">
                                  {cleanTicker(run.ticker)}
                                </span>
                              </td>
                              <td className="px-4 py-3 text-right font-mono-num">
                                {formatINR(run.quant_snapshot.price_metrics.last_close)}
                              </td>
                              <td
                                className={`px-4 py-3 text-xs ${
                                  (alpha ?? 0) >= 0
                                    ? 'text-[var(--state-pos)]'
                                    : 'text-[var(--state-neg)]'
                                }`}
                              >
                                {formatVsNifty(alpha)}
                              </td>
                              <td className="whitespace-nowrap px-4 py-3">
                                <span
                                  className={`chip px-2 py-0.5 text-xs font-medium ${
                                    run.chair.direction === 'OUTPERFORM'
                                      ? 'text-[var(--state-pos)]'
                                      : run.chair.direction === 'NEUTRAL'
                                        ? 'text-[var(--text-muted)]'
                                        : 'text-[var(--state-neg)]'
                                  }`}
                                >
                                  {formatDirectionShort(run.chair.direction)}
                                </span>
                              </td>
                              <td className="px-4 py-3 text-right font-mono-num">
                                {run.chair.probability_pct}%
                              </td>
                              <td className="px-4 py-3 text-right font-mono-num">
                                {pos && pos.action === 'ALLOCATE'
                                  ? formatINRWhole(pos.allocation_inr)
                                  : formatPositionAction('NO_TRADE')}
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

          {/* TAB 2: PRACTICE PORTFOLIO & BACKTEST */}
          {dashTab === 'portfolio' && (
            <PortfolioView
              watchlist={watchlist}
              allocation={allocation}
              simulation={simulation}
              loadingRebalance={loadingRebalance}
              loadingSim={loadingSim}
              demoAsOf={isDemoAllocation ? demoAsOf : null}
              onAddInstrument={handleSelectInstrument}
              onRebalance={handleRebalance}
              onRunSimulation={handleRunSimulation}
            />
          )}

          <footer className="flex flex-wrap items-center justify-between gap-2 hairline-t pt-5 text-xs text-[var(--text-muted)]">
            <span>For learning only — uses practice money, not financial advice.</span>
            <span>Shared Free-Tier Demo · Zero browser API key collection</span>
          </footer>
        </main>
      )}

      <InspectorDrawer
        run={inspectorState?.run ?? null}
        companyName={inspectorState ? getCompanyName(inspectorState.run.ticker, watchlist) : ''}
        initialTab={inspectorState?.tab ?? 'verdict'}
        initialChunkId={inspectorState?.chunkId ?? null}
        onClose={() => setInspectorState(null)}
      />
      <ShockModal
        open={shockOpen && Boolean(activeRun)}
        watchlist={watchlist}
        researchedRuns={runList}
        defaultTicker={activeRun?.ticker ?? selectedTicker}
        baselineRunId={activeRun?.run_id ?? null}
        loading={shockLoading}
        error={shockError}
        quotaError={shockQuotaError}
        diff={shockDiff}
        onBrowseDemo={() => {
          setShockOpen(false)
          setDashTab('portfolio')
        }}
        onClose={() => setShockOpen(false)}
        onSubmitShock={handleSubmitShock}
      />
    </div>
  )
}

export default App
