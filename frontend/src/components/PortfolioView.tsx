import { useState } from 'react'
import { RotateCcw, SlidersHorizontal, X } from 'lucide-react'
import type {
  PaperAllocation,
  PortfolioCustomization,
  SimulationResult,
  WatchlistInstrument,
} from '../types/veritas'
import {
  cleanTicker,
  daysAgoIsoDate,
  formatDateDDMMYYYY,
  formatDateRangeDDMMYYYY,
  formatINRWhole,
  formatPortfolioRationale,
  formatPositionAction,
  getCompanyName,
  humanizeProse,
  todayIsoDate,
} from '../utils/displayFormatters'
import { DateRangePicker } from './DateRangePicker'
import { EquityCurveChart } from './EquityCurveChart'
import { StockSearchBar } from './StockSearchBar'
import { TooltipTerm } from './TooltipTerm'

interface PortfolioViewProps {
  watchlist: WatchlistInstrument[]
  allocation: PaperAllocation | null
  simulation: SimulationResult | null
  loadingRebalance: boolean
  loadingSim: boolean
  demoAsOf?: string | null
  onAddInstrument?: (inst: WatchlistInstrument) => void
  onRebalance: (tickers: string[], config: PortfolioCustomization) => void
  onRunSimulation: (
    ticker: string,
    startDate: string,
    endDate: string,
    stepDays: number,
    capitalInr: number,
  ) => void
}

const DEFAULT_CONFIG: PortfolioCustomization = {
  paper_capital_inr: 1_000_000,
  max_single_position_weight: 0.2,
  max_sector_weight: 0.35,
  max_drawdown_limit: 0.1,
  min_conviction_for_trade: 55,
}

const CAPITAL_PRESETS = [
  { label: '₹1L', value: 100_000 },
  { label: '₹5L', value: 500_000 },
  { label: '₹10L', value: 1_000_000 },
  { label: '₹25L', value: 2_500_000 },
]

function RiskMeter({
  label,
  currentPct,
  limitPct,
  helpText,
}: {
  label: string
  currentPct: number
  limitPct: number
  helpText: string
}) {
  const ratio = Math.min(100, (currentPct / Math.max(limitPct, 0.01)) * 100)
  const over = currentPct > limitPct + 0.01

  return (
    <div className="subtle-card p-3.5">
      <div className="flex items-center justify-between text-xs">
        <span className="text-[var(--text-muted)]">
          <TooltipTerm label={label} explanation={helpText} />
        </span>
        <span
          className={`font-mono-num ${
            over ? 'text-[var(--state-neg)]' : 'text-[var(--text-primary)]'
          }`}
        >
          {currentPct.toFixed(1)}% / {limitPct.toFixed(0)}%
        </span>
      </div>
      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-[4px] bg-[var(--bg-surface)] hairline">
        <div
          className={`h-full ${over ? 'bg-[var(--state-neg)]' : 'bg-[var(--text-primary)]'}`}
          style={{ width: `${ratio}%` }}
        />
      </div>
    </div>
  )
}

export function PortfolioView({
  watchlist,
  allocation,
  simulation,
  loadingRebalance,
  loadingSim,
  demoAsOf = null,
  onAddInstrument,
  onRebalance,
  onRunSimulation,
}: PortfolioViewProps) {
  const [simTicker, setSimTicker] = useState(watchlist[0]?.ticker ?? 'HDFCBANK')
  const [endDate, setEndDate] = useState(() => todayIsoDate())
  const [startDate, setStartDate] = useState(() => daysAgoIsoDate(30))
  const [stepDays, setStepDays] = useState(7)
  const [selectedTickers, setSelectedTickers] = useState<string[]>(() =>
    watchlist.slice(0, 5).map((w) => w.ticker),
  )

  const [capitalInr, setCapitalInr] = useState(DEFAULT_CONFIG.paper_capital_inr)
  const [maxSinglePct, setMaxSinglePct] = useState(20)
  const [maxSectorPctSlider, setMaxSectorPctSlider] = useState(35)
  const [maxDrawdownPctSlider, setMaxDrawdownPctSlider] = useState(10)
  const [minConvictionPct, setMinConvictionPct] = useState(55)
  const [showCustomRules, setShowCustomRules] = useState(true)

  const currentConfig: PortfolioCustomization = {
    paper_capital_inr: Math.max(10_000, Math.min(100_000_000, capitalInr || 1_000_000)),
    max_single_position_weight: maxSinglePct / 100,
    max_sector_weight: maxSectorPctSlider / 100,
    max_drawdown_limit: maxDrawdownPctSlider / 100,
    min_conviction_for_trade: minConvictionPct,
  }

  const toggleTicker = (ticker: string) => {
    const clean = cleanTicker(ticker)
    setSelectedTickers((prev) =>
      prev.some((t) => cleanTicker(t) === clean)
        ? prev.filter((t) => cleanTicker(t) !== clean)
        : [...prev, clean],
    )
  }

  const handleSearchAdd = (inst: WatchlistInstrument) => {
    const clean = cleanTicker(inst.ticker)
    onAddInstrument?.(inst)
    setSelectedTickers((prev) =>
      prev.some((t) => cleanTicker(t) === clean) ? prev : [...prev, clean],
    )
    setSimTicker(clean)
  }

  const resetDefaults = () => {
    setCapitalInr(DEFAULT_CONFIG.paper_capital_inr)
    setMaxSinglePct(20)
    setMaxSectorPctSlider(35)
    setMaxDrawdownPctSlider(10)
    setMinConvictionPct(55)
  }

  const effectiveSelection =
    selectedTickers.length > 0 ? selectedTickers : watchlist.slice(0, 5).map((w) => w.ticker)

  const maxPositionPct = allocation
    ? Math.max(0, ...allocation.positions.map((p) => p.weight * 100))
    : 0

  const sectorTotals = new Map<string, number>()
  if (allocation) {
    for (const pos of allocation.positions) {
      sectorTotals.set(pos.sector, (sectorTotals.get(pos.sector) ?? 0) + pos.weight * 100)
    }
  }
  const maxSectorPct = sectorTotals.size > 0 ? Math.max(...sectorTotals.values()) : 0
  const simDrawdownPct = simulation?.max_drawdown_pct ?? 0
  const cashReserveInr = allocation?.cash_inr ?? currentConfig.paper_capital_inr
  const simCompanyName = getCompanyName(simTicker, watchlist)

  return (
    <div className="space-y-6">
      <section className="subtle-card p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs font-medium text-[var(--text-primary)]">
            Custom Practice Portfolio ({formatINRWhole(currentConfig.paper_capital_inr)} pretend budget)
          </div>
          {demoAsOf && (
            <span className="chip bg-[var(--bg-surface)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--text-primary)]">
              Pre-loaded Demo Portfolio · Updated {formatDateDDMMYYYY(demoAsOf)}
            </span>
          )}
        </div>
        <p className="mt-1 text-xs leading-relaxed text-[var(--text-muted)]">
          <strong>Practice Portfolio:</strong> Pick any NSE stocks and set your own budget and
          safety limits to divide pretend money without touching real funds.{' '}
          <strong>History Check:</strong> Replays past weeks using only old data available on each
          day to see if this plan beat Nifty 50.
        </p>
      </section>

      {/* Summary KPI Row */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="surface-card p-4">
          <div className="text-xs text-[var(--text-muted)]">
            History Return ({simCompanyName})
          </div>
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
              explanation="Practice strategy return minus Nifty 50 return over the same dates."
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
          <div className="text-xs text-[var(--text-muted)]">Practice Cash Left</div>
          <div className="mt-1.5 font-mono-num text-2xl text-[var(--text-primary)]">
            {formatINRWhole(cashReserveInr)}
          </div>
        </div>

        <div className="surface-card p-4">
          <div className="text-xs text-[var(--text-muted)]">Biggest Drop in Test</div>
          <div className="mt-1.5 font-mono-num text-2xl text-[var(--text-primary)]">
            {simulation ? `${simulation.max_drawdown_pct.toFixed(2)}%` : '—'}
          </div>
        </div>
      </section>

      {/* Part A: Multi-Stock Customizable Practice Portfolio */}
      <section className="surface-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 hairline-b pb-4">
          <div>
            <h2 className="text-base font-medium text-[var(--text-primary)]">
              Build Your {formatINRWhole(currentConfig.paper_capital_inr)} Practice Portfolio
            </h2>
            <p className="mt-0.5 text-xs text-[var(--text-muted)]">
              Search or pick NSE stocks below and tune your safety rules before sizing.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setShowCustomRules((prev) => !prev)}
              className="btn-ghost inline-flex items-center gap-1.5 px-3 py-1.5 text-xs"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>{showCustomRules ? 'Hide Custom Rules' : 'Customize Rules'}</span>
            </button>
            <button
              type="button"
              disabled={loadingRebalance || selectedTickers.length === 0}
              onClick={() => onRebalance(effectiveSelection, currentConfig)}
              className="btn-cta px-4 py-1.5 text-xs disabled:opacity-50"
            >
              {loadingRebalance
                ? 'Checking Selected Stocks…'
                : `Build Practice Portfolio (${selectedTickers.length})`}
            </button>
          </div>
        </div>

        {/* Add any NSE Stock + Basket Chips */}
        <div className="mt-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-[260px] flex-1">
              <StockSearchBar
                watchlist={watchlist}
                selectedTicker={simTicker}
                onSelectInstrument={handleSearchAdd}
                placeholder="Add any NSE stock to your basket — Tata Motors, Zomato, Infosys..."
                enableShortcut={false}
              />
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setSelectedTickers(watchlist.slice(0, 5).map((w) => w.ticker))}
                className="chip bg-[var(--bg-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-primary)] hover:opacity-80"
              >
                Top 5
              </button>
              <button
                type="button"
                onClick={() => setSelectedTickers(watchlist.map((w) => w.ticker))}
                className="chip bg-[var(--bg-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-primary)] hover:opacity-80"
              >
                All ({watchlist.length})
              </button>
              <button
                type="button"
                onClick={() => setSelectedTickers([])}
                className="chip bg-[var(--bg-surface)] px-2.5 py-1 text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              >
                Clear
              </button>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {watchlist.map((inst) => {
              const active = selectedTickers.some(
                (t) => cleanTicker(t) === cleanTicker(inst.ticker),
              )
              return (
                <button
                  key={inst.ticker}
                  type="button"
                  onClick={() => toggleTicker(inst.ticker)}
                  className={`chip inline-flex items-center gap-1 px-3 py-1 text-xs transition-colors ${
                    active
                      ? 'bg-[var(--ink-btn-bg)] text-[var(--ink-btn-text)]'
                      : 'bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  <span>{inst.company_name}</span>
                  <span className="font-mono-num text-[10px] opacity-70">
                    {cleanTicker(inst.ticker)}
                  </span>
                  {active && <X className="ml-0.5 h-3 w-3 opacity-75" />}
                </button>
              )
            })}
          </div>
        </div>

        {/* Custom Capital & Risk Caps Panel */}
        {showCustomRules && (
          <div className="subtle-card mt-4 space-y-4 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-medium text-[var(--text-primary)]">
                Your Practice Budget &amp; Safety Rules
              </div>
              <button
                type="button"
                onClick={resetDefaults}
                className="inline-flex items-center gap-1 text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
              >
                <RotateCcw className="h-3 w-3" />
                <span>Reset defaults</span>
              </button>
            </div>

            {/* Budget Row */}
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="text-xs text-[var(--text-muted)]">Starting Budget:</span>
              <div className="flex flex-wrap gap-1.5">
                {CAPITAL_PRESETS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    onClick={() => setCapitalInr(p.value)}
                    className={`chip px-2.5 py-1 font-mono-num text-xs ${
                      capitalInr === p.value
                        ? 'bg-[var(--ink-btn-bg)] text-[var(--ink-btn-text)]'
                        : 'bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
              <label className="flex items-center gap-1.5 text-xs text-[var(--text-muted)]">
                <span>Custom ₹:</span>
                <input
                  type="number"
                  min={10000}
                  max={100000000}
                  step={10000}
                  value={capitalInr}
                  onChange={(e) => setCapitalInr(Number(e.target.value))}
                  className="chip w-32 bg-[var(--bg-surface)] px-2.5 py-1 font-mono-num text-xs text-[var(--text-primary)]"
                />
              </label>
            </div>

            {/* 4 Clean Sliders */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <label className="block text-xs">
                <div className="flex justify-between text-[var(--text-muted)]">
                  <span>One Stock Max</span>
                  <span className="font-mono-num text-[var(--text-primary)]">{maxSinglePct}%</span>
                </div>
                <input
                  type="range"
                  min={5}
                  max={40}
                  step={5}
                  value={maxSinglePct}
                  onChange={(e) => setMaxSinglePct(Number(e.target.value))}
                  className="mt-1.5 w-full accent-[var(--text-primary)]"
                />
              </label>

              <label className="block text-xs">
                <div className="flex justify-between text-[var(--text-muted)]">
                  <span>One Industry Max</span>
                  <span className="font-mono-num text-[var(--text-primary)]">
                    {maxSectorPctSlider}%
                  </span>
                </div>
                <input
                  type="range"
                  min={15}
                  max={70}
                  step={5}
                  value={maxSectorPctSlider}
                  onChange={(e) => setMaxSectorPctSlider(Number(e.target.value))}
                  className="mt-1.5 w-full accent-[var(--text-primary)]"
                />
              </label>

              <label className="block text-xs">
                <div className="flex justify-between text-[var(--text-muted)]">
                  <span>Drop Safety Brake</span>
                  <span className="font-mono-num text-[var(--text-primary)]">
                    {maxDrawdownPctSlider}%
                  </span>
                </div>
                <input
                  type="range"
                  min={5}
                  max={25}
                  step={1}
                  value={maxDrawdownPctSlider}
                  onChange={(e) => setMaxDrawdownPctSlider(Number(e.target.value))}
                  className="mt-1.5 w-full accent-[var(--text-primary)]"
                />
              </label>

              <label className="block text-xs">
                <div className="flex justify-between text-[var(--text-muted)]">
                  <span>Minimum Odds to Buy</span>
                  <span className="font-mono-num text-[var(--text-primary)]">
                    {minConvictionPct}%
                  </span>
                </div>
                <input
                  type="range"
                  min={50}
                  max={75}
                  step={1}
                  value={minConvictionPct}
                  onChange={(e) => setMinConvictionPct(Number(e.target.value))}
                  className="mt-1.5 w-full accent-[var(--text-primary)]"
                />
              </label>
            </div>
          </div>
        )}

        <div className="mt-4">
          <div className="mb-2 text-xs font-medium text-[var(--text-muted)]">
            Active Safety Limits (Practice Money Only)
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <RiskMeter
              label="One Stock Limit"
              currentPct={maxPositionPct}
              limitPct={(allocation?.max_single_position_cap ?? currentConfig.max_single_position_weight) * 100}
              helpText={`Never put more than ${maxSinglePct}% into any single company.`}
            />
            <RiskMeter
              label="One Industry Limit"
              currentPct={maxSectorPct}
              limitPct={(allocation?.max_sector_cap ?? currentConfig.max_sector_weight) * 100}
              helpText={`Never put more than ${maxSectorPctSlider}% into one sector like Banking or IT.`}
            />
            <RiskMeter
              label="Drop Safety Brake"
              currentPct={simDrawdownPct}
              limitPct={(allocation?.max_drawdown_limit ?? currentConfig.max_drawdown_limit) * 100}
              helpText={`Reduces risk automatically if portfolio losses approach ${maxDrawdownPctSlider}%.`}
            />
          </div>
        </div>

        {allocation && (
          <>
            <div className="mt-5 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="hairline-b bg-[var(--bg-subtle)] text-xs text-[var(--text-muted)]">
                    <th className="px-4 py-2.5 font-medium">Company</th>
                    <th className="px-4 py-2.5 font-medium">Sector</th>
                    <th className="px-4 py-2.5 font-medium">Decision</th>
                    <th className="px-4 py-2.5 text-right font-medium">Share</th>
                    <th className="px-4 py-2.5 text-right font-medium">Practice Amount</th>
                    <th className="px-4 py-2.5 font-medium">Why</th>
                  </tr>
                </thead>
                <tbody>
                  {allocation.positions.map((pos) => (
                    <tr key={pos.ticker} className="hairline-b">
                      <td className="whitespace-nowrap px-4 py-3 font-medium text-[var(--text-primary)]">
                        <span>{getCompanyName(pos.ticker, watchlist)}</span>
                        <span className="ml-1.5 font-mono-num text-xs font-normal text-[var(--text-muted)]">
                          {cleanTicker(pos.ticker)}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-xs text-[var(--text-muted)]">
                        {pos.sector}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <span
                          className={`chip px-2 py-0.5 text-[11px] font-medium ${
                            pos.action === 'ALLOCATE'
                              ? 'text-[var(--state-pos)]'
                              : 'text-[var(--text-muted)]'
                          }`}
                        >
                          {formatPositionAction(pos.action)}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono-num text-[var(--text-primary)]">
                        {(pos.weight * 100).toFixed(1)}%
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right font-mono-num text-[var(--text-primary)]">
                        {formatINRWhole(pos.allocation_inr)}
                      </td>
                      <td className="min-w-[260px] px-4 py-3 text-xs leading-relaxed text-[var(--text-muted)]">
                        {formatPortfolioRationale(
                          pos.rationale,
                          pos.action,
                          pos.weight,
                          maxSinglePct,
                        )}
                      </td>
                    </tr>
                  ))}
                  <tr className="bg-[var(--bg-subtle)]">
                    <td className="whitespace-nowrap px-4 py-3 font-medium text-[var(--text-primary)]">
                      Cash Reserve
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-[var(--text-muted)]">
                      Cash
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-[var(--text-muted)]">
                      Hold
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right font-mono-num text-[var(--text-primary)]">
                      {(allocation.cash_weight * 100).toFixed(1)}%
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right font-mono-num text-[var(--text-primary)]">
                      {formatINRWhole(allocation.cash_inr)}
                    </td>
                    <td className="px-4 py-3 text-xs text-[var(--text-muted)]">
                      Kept uninvested for safety
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            {allocation.stress_tests.length > 0 && (
              <div className="mt-6">
                <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                  What if the market drops?
                </h3>
                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  {allocation.stress_tests.map((sc) => (
                    <div key={sc.scenario_name} className="subtle-card p-3.5">
                      <div className="text-xs font-medium text-[var(--text-primary)]">
                        {sc.scenario_name}
                      </div>
                      <div
                        className={`mt-1 font-mono-num text-base ${
                          sc.breaches_drawdown_limit
                            ? 'text-[var(--state-neg)]'
                            : 'text-[var(--text-primary)]'
                        }`}
                      >
                        {sc.portfolio_impact_pct.toFixed(1)}% ({formatINRWhole(sc.portfolio_impact_inr)})
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">
                        {humanizeProse(sc.description)}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </section>

      {/* Part B: History Check */}
      <section className="surface-card p-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="text-base font-medium text-[var(--text-primary)]">
              History Check · How would this stock perform vs. Nifty 50?
            </h2>
            <p className="mt-0.5 text-xs text-[var(--text-muted)]">
              Replays past dates starting with {formatINRWhole(currentConfig.paper_capital_inr)}{' '}
              using only old data available at each step.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Company for history test"
              value={simTicker}
              onChange={(e) => setSimTicker(e.target.value)}
              className="chip bg-[var(--bg-surface)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
            >
              {watchlist.map((inst) => (
                <option key={inst.ticker} value={inst.ticker}>
                  {inst.company_name} ({cleanTicker(inst.ticker)})
                </option>
              ))}
            </select>
            <DateRangePicker
              startDate={startDate}
              endDate={endDate}
              label="History check date range"
              onChange={(nextStart, nextEnd) => {
                setStartDate(nextStart)
                setEndDate(nextEnd)
              }}
            />
            <select
              aria-label="Check frequency"
              value={stepDays}
              onChange={(e) => setStepDays(Number(e.target.value))}
              className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            >
              <option value={7}>Every Week</option>
              <option value={14}>Every 2 Weeks</option>
              <option value={30}>Every Month</option>
            </select>
            <button
              type="button"
              disabled={loadingSim}
              onClick={() =>
                onRunSimulation(
                  simTicker,
                  startDate,
                  endDate,
                  stepDays,
                  currentConfig.paper_capital_inr,
                )
              }
              className="btn-ink px-4 py-1.5 text-xs disabled:opacity-50"
            >
              {loadingSim ? 'Testing History…' : 'Run History Test'}
            </button>
          </div>
        </div>
      </section>

      {simulation && (
        <EquityCurveChart
          points={simulation.points}
          title={`${formatDateRangeDDMMYYYY(simulation.start_date, simulation.end_date)} Simulation`}
          companyName={getCompanyName(simulation.ticker, watchlist)}
        />
      )}
    </div>
  )
}
