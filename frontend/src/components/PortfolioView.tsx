import { useState } from 'react'
import type {
  PaperAllocation,
  SimulationResult,
  WatchlistInstrument,
} from '../types/veritas'
import {
  cleanTicker,
  formatDateWindow,
  formatPositionAction,
  getCompanyName,
  humanizeProse,
} from '../utils/displayFormatters'
import { EquityCurveChart } from './EquityCurveChart'
import { TooltipTerm } from './TooltipTerm'

interface PortfolioViewProps {
  watchlist: WatchlistInstrument[]
  allocation: PaperAllocation | null
  simulation: SimulationResult | null
  loadingRebalance: boolean
  loadingSim: boolean
  onRebalance: (tickers: string[]) => void
  onRunSimulation: (ticker: string, startDate: string, endDate: string, stepDays: number) => void
}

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
  onRebalance,
  onRunSimulation,
}: PortfolioViewProps) {
  const [simTicker, setSimTicker] = useState(watchlist[0]?.ticker ?? 'HDFCBANK')
  const [startDate, setStartDate] = useState('2026-09-15')
  const [endDate, setEndDate] = useState('2026-12-08')
  const [stepDays, setStepDays] = useState(7)
  const [selectedTickers, setSelectedTickers] = useState<string[]>(() =>
    watchlist.slice(0, 5).map((w) => w.ticker),
  )

  const toggleTicker = (ticker: string) => {
    setSelectedTickers((prev) =>
      prev.includes(ticker) ? prev.filter((t) => t !== ticker) : [...prev, ticker],
    )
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
  const cashReserveInr = allocation?.cash_inr ?? 1_000_000
  const simCompanyName = getCompanyName(simTicker, watchlist)

  return (
    <div className="space-y-6">
      <section className="subtle-card p-4">
        <div className="text-xs font-medium text-[var(--text-primary)]">
          Practice with ₹10,00,000 safely
        </div>
        <p className="mt-1 text-xs leading-relaxed text-[var(--text-muted)]">
          <strong>Practice Portfolio:</strong> Splits ₹10,00,000 pretend money across the stocks
          you pick using built-in safety limits. <strong>History Check:</strong> Replays past weeks
          to see if this plan beat Nifty 50.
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
            ₹{cashReserveInr.toLocaleString('en-IN')}
          </div>
        </div>

        <div className="surface-card p-4">
          <div className="text-xs text-[var(--text-muted)]">Biggest Drop in Test</div>
          <div className="mt-1.5 font-mono-num text-2xl text-[var(--text-primary)]">
            {simulation ? `${simulation.max_drawdown_pct.toFixed(2)}%` : '—'}
          </div>
        </div>
      </section>

      {/* Part A: Multi-Stock Practice Portfolio */}
      <section className="surface-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 hairline-b pb-4">
          <div>
            <h2 className="text-base font-medium text-[var(--text-primary)]">
              Build a Safe ₹10,00,000 Practice Portfolio
            </h2>
            <p className="mt-0.5 text-xs text-[var(--text-muted)]">
              Pick companies below to divide practice money with built-in safety limits.
            </p>
          </div>
          <button
            type="button"
            disabled={loadingRebalance || effectiveSelection.length === 0}
            onClick={() => onRebalance(effectiveSelection)}
            className="btn-cta px-4 py-1.5 text-xs disabled:opacity-50"
          >
            {loadingRebalance
              ? 'Checking Selected Stocks…'
              : `Build Practice Portfolio (${effectiveSelection.length})`}
          </button>
        </div>

        <div className="mt-4 flex flex-wrap gap-1.5">
          {watchlist.map((inst) => {
            const active = selectedTickers.includes(inst.ticker)
            return (
              <button
                key={inst.ticker}
                type="button"
                onClick={() => toggleTicker(inst.ticker)}
                className={`chip px-3 py-1 text-xs transition-colors ${
                  active
                    ? 'bg-[var(--ink-btn-bg)] text-[var(--ink-btn-text)]'
                    : 'bg-[var(--bg-surface)] text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                <span>{inst.company_name}</span>
                <span className="ml-1.5 font-mono-num text-[10px] opacity-70">
                  {cleanTicker(inst.ticker)}
                </span>
              </button>
            )
          })}
        </div>

        <div className="mt-4">
          <div className="mb-2 text-xs font-medium text-[var(--text-muted)]">
            Safety Limits (Practice Money Only)
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <RiskMeter
              label="One Stock Limit"
              currentPct={maxPositionPct}
              limitPct={(allocation?.max_single_position_cap ?? 0.2) * 100}
              helpText="Never put more than 20% into any single company."
            />
            <RiskMeter
              label="One Industry Limit"
              currentPct={maxSectorPct}
              limitPct={(allocation?.max_sector_cap ?? 0.35) * 100}
              helpText="Never put more than 35% into one sector like Banking or IT."
            />
            <RiskMeter
              label="Drop Safety Brake"
              currentPct={simDrawdownPct}
              limitPct={(allocation?.max_drawdown_limit ?? 0.1) * 100}
              helpText="Reduces risk automatically if portfolio losses approach 10%."
            />
          </div>
        </div>

        {allocation && (
          <>
            <div className="mt-5 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="hairline-b bg-[var(--bg-subtle)] text-xs text-[var(--text-muted)]">
                    <th className="px-3 py-2 font-medium">Company</th>
                    <th className="px-3 py-2 font-medium">Sector</th>
                    <th className="px-3 py-2 font-medium">Decision</th>
                    <th className="px-3 py-2 text-right font-medium">Share</th>
                    <th className="px-3 py-2 text-right font-medium">Practice Amount</th>
                    <th className="px-3 py-2 font-medium">Why</th>
                  </tr>
                </thead>
                <tbody>
                  {allocation.positions.map((pos) => (
                    <tr key={pos.ticker} className="hairline-b">
                      <td className="px-3 py-2.5 font-medium text-[var(--text-primary)]">
                        <span>{getCompanyName(pos.ticker, watchlist)}</span>
                        <span className="ml-1.5 font-mono-num text-xs font-normal text-[var(--text-muted)]">
                          {cleanTicker(pos.ticker)}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 text-xs text-[var(--text-muted)]">{pos.sector}</td>
                      <td className="px-3 py-2.5">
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
                      <td className="px-3 py-2.5 text-right font-mono-num text-[var(--text-primary)]">
                        {(pos.weight * 100).toFixed(1)}%
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono-num text-[var(--text-primary)]">
                        ₹{pos.allocation_inr.toLocaleString('en-IN')}
                      </td>
                      <td className="px-3 py-2.5 text-xs text-[var(--text-muted)]">
                        {humanizeProse(pos.rationale)}
                      </td>
                    </tr>
                  ))}
                  <tr className="bg-[var(--bg-subtle)]">
                    <td className="px-3 py-2.5 font-medium text-[var(--text-primary)]">
                      Cash Reserve
                    </td>
                    <td className="px-3 py-2.5 text-xs text-[var(--text-muted)]">Cash</td>
                    <td className="px-3 py-2.5 text-xs text-[var(--text-muted)]">Hold</td>
                    <td className="px-3 py-2.5 text-right font-mono-num text-[var(--text-primary)]">
                      {(allocation.cash_weight * 100).toFixed(1)}%
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono-num text-[var(--text-primary)]">
                      ₹{allocation.cash_inr.toLocaleString('en-IN')}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-[var(--text-muted)]">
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
                        {sc.portfolio_impact_pct.toFixed(1)}% (₹
                        {sc.portfolio_impact_inr.toLocaleString('en-IN')})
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
              Replays past dates using only old data available at each step.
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
            <input
              type="date"
              aria-label="Start date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
            />
            <span className="text-xs text-[var(--text-muted)]">to</span>
            <input
              type="date"
              aria-label="End date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
            />
            <select
              aria-label="Check frequency"
              value={stepDays}
              onChange={(e) => setStepDays(Number(e.target.value))}
              className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            >
              <option value={7}>Every Week</option>
              <option value={14}>Every 2 Weeks</option>
            </select>
            <button
              type="button"
              disabled={loadingSim}
              onClick={() => onRunSimulation(simTicker, startDate, endDate, stepDays)}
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
          title={formatDateWindow(simulation.start_date, simulation.end_date)}
          companyName={getCompanyName(simulation.ticker, watchlist)}
        />
      )}
    </div>
  )
}
