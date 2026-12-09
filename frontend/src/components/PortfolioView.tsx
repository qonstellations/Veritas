import { useState } from 'react'
import type {
  PaperAllocation,
  SimulationResult,
  WatchlistInstrument,
} from '../types/veritas'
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

  return (
    <div className="space-y-6">
      {/* Simulation Runner */}
      <section className="surface-card p-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="text-base font-medium text-[var(--text-primary)]">
              Point-in-Time Historical Replay
            </h2>
            <p className="mt-0.5 text-xs text-[var(--text-muted)]">
              Steps through [start_date, end_date] using strict &lt;= as_of candles and filings.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <select
              aria-label="Simulation ticker"
              value={simTicker}
              onChange={(e) => setSimTicker(e.target.value)}
              className="chip bg-[var(--bg-surface)] px-3 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
            >
              {watchlist.map((inst) => (
                <option key={inst.ticker} value={inst.ticker}>
                  {inst.ticker}
                </option>
              ))}
            </select>
            <input
              type="date"
              aria-label="Simulation start date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
            />
            <span className="text-xs text-[var(--text-muted)]">to</span>
            <input
              type="date"
              aria-label="Simulation end date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
            />
            <select
              aria-label="Step interval"
              value={stepDays}
              onChange={(e) => setStepDays(Number(e.target.value))}
              className="chip bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
            >
              <option value={7}>Weekly (7d)</option>
              <option value={14}>Biweekly (14d)</option>
            </select>
            <button
              type="button"
              disabled={loadingSim}
              onClick={() => onRunSimulation(simTicker, startDate, endDate, stepDays)}
              className="btn-ink px-4 py-1.5 text-xs disabled:opacity-50"
            >
              {loadingSim ? 'Running…' : 'Run Simulation'}
            </button>
          </div>
        </div>
      </section>

      {simulation && <EquityCurveChart points={simulation.points} ticker={simulation.ticker} />}

      {/* Paper Portfolio & Risk Meters */}
      <section className="surface-card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 hairline-b pb-4">
          <div>
            <h2 className="text-base font-medium text-[var(--text-primary)]">
              Paper Portfolio & Risk Guardrails
            </h2>
            <p className="mt-0.5 text-xs text-[var(--text-muted)]">
              Virtual ₹10,00,000 capital · Deterministic Python sizing · NO_TRADE-capable
            </p>
          </div>
          <button
            type="button"
            disabled={loadingRebalance}
            onClick={() => onRebalance(watchlist.slice(0, 5).map((w) => w.ticker))}
            className="btn-ink px-4 py-1.5 text-xs disabled:opacity-50"
          >
            {loadingRebalance ? 'Rebalancing…' : 'Rebalance Top 5 Watchlist'}
          </button>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <RiskMeter
            label="Single-Stock Cap"
            currentPct={maxPositionPct}
            limitPct={(allocation?.max_single_position_cap ?? 0.2) * 100}
            helpText="Maximum paper allocation allowed in any single stock (20%)."
          />
          <RiskMeter
            label="Sector Exposure Cap"
            currentPct={maxSectorPct}
            limitPct={(allocation?.max_sector_cap ?? 0.35) * 100}
            helpText="Maximum combined weight allowed in any single sector (35%)."
          />
          <RiskMeter
            label="Max Drawdown Guard"
            currentPct={simDrawdownPct}
            limitPct={(allocation?.max_drawdown_limit ?? 0.1) * 100}
            helpText="Peak-to-trough drop threshold (10%) that triggers automatic cash scaling."
          />
        </div>

        {allocation && (
          <>
            <div className="mt-5 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="hairline-b bg-[var(--bg-subtle)] text-xs text-[var(--text-muted)]">
                    <th className="px-3 py-2 font-medium">Ticker</th>
                    <th className="px-3 py-2 font-medium">Sector</th>
                    <th className="px-3 py-2 font-medium">Action</th>
                    <th className="px-3 py-2 text-right font-medium">Weight</th>
                    <th className="px-3 py-2 text-right font-medium">Paper Allocation</th>
                    <th className="px-3 py-2 font-medium">Deterministic Rationale</th>
                  </tr>
                </thead>
                <tbody>
                  {allocation.positions.map((pos) => (
                    <tr key={pos.ticker} className="hairline-b">
                      <td className="px-3 py-2.5 font-mono-num font-medium text-[var(--text-primary)]">
                        {pos.ticker}
                      </td>
                      <td className="px-3 py-2.5 text-xs text-[var(--text-muted)]">{pos.sector}</td>
                      <td className="px-3 py-2.5">
                        <span
                          className={`chip px-2 py-0.5 font-mono-num text-[11px] ${
                            pos.action === 'ALLOCATE'
                              ? 'text-[var(--state-pos)]'
                              : 'text-[var(--text-muted)]'
                          }`}
                        >
                          {pos.action}
                        </span>
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono-num text-[var(--text-primary)]">
                        {(pos.weight * 100).toFixed(2)}%
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono-num text-[var(--text-primary)]">
                        ₹{pos.allocation_inr.toLocaleString('en-IN')}
                      </td>
                      <td className="px-3 py-2.5 text-xs text-[var(--text-muted)]">
                        {pos.rationale}
                      </td>
                    </tr>
                  ))}
                  <tr className="bg-[var(--bg-subtle)]">
                    <td className="px-3 py-2.5 font-mono-num font-medium text-[var(--text-primary)]">
                      PAPER CASH
                    </td>
                    <td className="px-3 py-2.5 text-xs text-[var(--text-muted)]">Reserve</td>
                    <td className="px-3 py-2.5 font-mono-num text-xs text-[var(--text-muted)]">
                      HELD
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono-num text-[var(--text-primary)]">
                      {(allocation.cash_weight * 100).toFixed(2)}%
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono-num text-[var(--text-primary)]">
                      ₹{allocation.cash_inr.toLocaleString('en-IN')}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-[var(--text-muted)]">
                      Unallocated capital buffer
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            {allocation.stress_tests.length > 0 && (
              <div className="mt-6">
                <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                  Adverse Scenario Stress Tests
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
                        {sc.portfolio_impact_pct.toFixed(2)}% (₹
                        {sc.portfolio_impact_inr.toLocaleString('en-IN')})
                      </div>
                      <p className="mt-1 text-xs text-[var(--text-muted)]">{sc.description}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  )
}
