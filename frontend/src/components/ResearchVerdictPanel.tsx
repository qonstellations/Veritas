import { AlertTriangle, CheckCircle2, FileSearch, ShieldAlert, XCircle } from 'lucide-react'
import type { ResearchRunResult } from '../types/veritas'
import { TooltipTerm } from './TooltipTerm'

interface ResearchVerdictPanelProps {
  run: ResearchRunResult
  onOpenEvidence: (chunkId?: string) => void
  onOpenShock: () => void
}

function formatSignedPct(val: number | null): string {
  if (val === null || val === undefined) return '—'
  const sign = val > 0 ? '+' : ''
  return `${sign}${val.toFixed(2)}%`
}

function directionLabel(direction: ResearchRunResult['chair']['direction']): string {
  switch (direction) {
    case 'OUTPERFORM':
      return 'Likely to Beat Nifty 50'
    case 'UNDERPERFORM':
      return 'Likely to Trail Nifty 50'
    case 'NEUTRAL':
      return 'In-Line With Market (Hold / Watch)'
    case 'NO_TRADE':
      return 'NO TRADE — Stay Safely in Cash'
  }
}

export function ResearchVerdictPanel({
  run,
  onOpenEvidence,
  onOpenShock,
}: ResearchVerdictPanelProps) {
  const pos = run.portfolio_allocation.positions[0]
  const pm = run.quant_snapshot.price_metrics
  const fund = run.quant_snapshot.fundamentals
  const struckCount = run.red_team.rejected_claim_ids.length
  const rulingByClaim = new Map(run.red_team.rulings.map((r) => [r.claim_id, r]))

  const isPositive = run.chair.direction === 'OUTPERFORM'
  const isNegative = run.chair.direction === 'UNDERPERFORM'
  const verdictColor = isPositive
    ? 'text-[var(--state-pos)]'
    : isNegative
      ? 'text-[var(--state-neg)]'
      : 'text-[var(--text-primary)]'

  return (
    <div className="space-y-6">
      {/* 1. Chair Plain-English Verdict Hero */}
      <section className="surface-card p-6">
        <div className="flex flex-wrap items-start justify-between gap-4 hairline-b pb-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono-num text-xs uppercase tracking-wider text-[var(--text-muted)]">
                Chair&apos;s Final Verdict
              </span>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-[11px] text-[var(--text-primary)]">
                {run.ticker} · {run.quant_snapshot.sector}
              </span>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-[11px] text-[var(--text-muted)]">
                Date Locked: {run.as_of}
              </span>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-[11px] text-[var(--text-muted)]">
                Data: {run.quant_snapshot.source}
              </span>
            </div>

            <div className="mt-3 flex flex-wrap items-baseline gap-3">
              <h2 className={`text-2xl font-medium tracking-[-0.02em] ${verdictColor}`}>
                {directionLabel(run.chair.direction)}
              </h2>
              <span className="chip bg-[var(--bg-subtle)] px-2.5 py-1 font-mono-num text-xs font-medium text-[var(--text-primary)]">
                {run.chair.probability_pct}% Confidence · {run.chair.horizon_weeks} Weeks
              </span>
            </div>
          </div>

          <div className="subtle-card min-w-[210px] px-4 py-3 text-right">
            <div className="text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
              Safe Paper Allocation (of ₹10L)
            </div>
            <div className="mt-1 font-mono-num text-xl font-medium text-[var(--text-primary)]">
              {pos && pos.action === 'ALLOCATE'
                ? `₹${pos.allocation_inr.toLocaleString('en-IN')}`
                : '₹0 (NO_TRADE)'}
            </div>
            <div className="font-mono-num text-xs text-[var(--text-muted)]">
              {pos && pos.action === 'ALLOCATE'
                ? `${(pos.weight * 100).toFixed(2)}% portfolio weight · capped at 20%`
                : 'Capital kept in cash for safety'}
            </div>
          </div>
        </div>

        {/* Plain English Explanation */}
        <div className="mt-5 grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <h3 className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
              Why the Committee Reached This Call (Plain English)
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-[var(--text-primary)]">
              {run.chair.plain_english_summary}
            </p>
            <p className="mt-2 font-mono-num text-xs text-[var(--text-muted)]">
              Forecast: {run.chair.forecast_statement}
            </p>

            {/* Quick Clickable Verified Citations */}
            {run.chair.cited_chunk_ids.length > 0 && (
              <div className="mt-4 flex flex-wrap items-center gap-1.5">
                <span className="mr-1 text-xs text-[var(--text-muted)]">Sources used:</span>
                {run.chair.cited_chunk_ids.map((cid) => (
                  <button
                    key={cid}
                    type="button"
                    onClick={() => onOpenEvidence(cid)}
                    className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-[11px] text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                  >
                    [{cid}]
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="lg:col-span-4 space-y-3">
            <div className="subtle-card p-4">
              <div className="text-xs font-medium text-[var(--text-primary)]">
                What Would Prove This Call Wrong?
              </div>
              <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-[var(--text-muted)]">
                {run.chair.invalidation_triggers.map((trig, idx) => (
                  <li key={idx}>• {trig}</li>
                ))}
              </ul>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => onOpenEvidence()}
                className="btn-ghost inline-flex flex-1 items-center justify-center gap-1.5 px-3 py-2 text-xs"
              >
                <FileSearch className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Inspect {run.evidence_chunks.length} Sources</span>
              </button>
              <button
                type="button"
                onClick={onOpenShock}
                className="btn-ink inline-flex flex-1 items-center justify-center gap-1.5 px-3 py-2 text-xs"
              >
                <ShieldAlert className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Stress-Test Thesis</span>
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* 2. Key Numbers in Plain English */}
      <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <div className="surface-card p-3.5">
          <div className="text-xs text-[var(--text-muted)]">Stock Price</div>
          <div className="mt-1 font-mono-num text-lg text-[var(--text-primary)]">
            ₹{pm.last_close.toFixed(2)}
          </div>
          <div className="mt-1 text-[11px] text-[var(--text-muted)]">Latest close price</div>
        </div>

        <div className="surface-card p-3.5">
          <div className="text-xs text-[var(--text-muted)]">
            <TooltipTerm
              label="3M vs Nifty 50"
              explanation="Compares this stock's 3-month return against India's top 50 stock index."
            />
          </div>
          <div
            className={`mt-1 font-mono-num text-lg ${
              (pm.vs_nifty50_3m_pct ?? 0) >= 0
                ? 'text-[var(--state-pos)]'
                : 'text-[var(--state-neg)]'
            }`}
          >
            {formatSignedPct(pm.vs_nifty50_3m_pct)}
          </div>
          <div className="mt-1 text-[11px] text-[var(--text-muted)]">
            {(pm.vs_nifty50_3m_pct ?? 0) >= 0 ? 'Beat market index' : 'Trailed market index'}
          </div>
        </div>

        <div className="surface-card p-3.5">
          <div className="text-xs text-[var(--text-muted)]">
            <TooltipTerm
              label="Price Swing Risk"
              explanation="30-day annualized volatility. Lower percentages indicate calmer price action."
            />
          </div>
          <div className="mt-1 font-mono-num text-lg text-[var(--text-primary)]">
            {pm.annualized_volatility_30d !== null
              ? `${pm.annualized_volatility_30d.toFixed(1)}%`
              : '—'}
          </div>
          <div className="mt-1 text-[11px] text-[var(--text-muted)]">30-day volatility</div>
        </div>

        <div className="surface-card p-3.5">
          <div className="text-xs text-[var(--text-muted)]">
            <TooltipTerm
              label="P/E Ratio"
              explanation="Price divided by earnings: rupees investors pay for ₹1 of yearly profit."
            />
          </div>
          <div className="mt-1 font-mono-num text-lg text-[var(--text-primary)]">
            {fund.pe_ratio !== null ? `${fund.pe_ratio.toFixed(1)}x` : '—'}
          </div>
          <div className="mt-1 text-[11px] text-[var(--text-muted)]">Valuation multiple</div>
        </div>

        <div className="surface-card p-3.5">
          <div className="text-xs text-[var(--text-muted)]">Sales / Margin</div>
          <div className="mt-1 font-mono-num text-lg text-[var(--text-primary)]">
            {formatSignedPct(fund.revenue_growth_yoy_pct)}
          </div>
          <div className="mt-1 text-[11px] text-[var(--text-muted)]">
            Net margin {fund.net_margin_pct !== null ? `${fund.net_margin_pct.toFixed(1)}%` : '—'}
          </div>
        </div>

        <div className="surface-card p-3.5">
          <div className="text-xs text-[var(--text-muted)]">Fact-Check Score</div>
          <div
            className={`mt-1 font-mono-num text-lg ${
              run.citation_report.passed ? 'text-[var(--state-pos)]' : 'text-[var(--state-neg)]'
            }`}
          >
            {run.citation_report.citation_accuracy_pct.toFixed(0)}%
          </div>
          <div className="mt-1 text-[11px] text-[var(--text-muted)]">
            {struckCount === 0 ? '0 claims struck' : `${struckCount} struck from record`}
          </div>
        </div>
      </section>

      {/* 3. Inline 3-Column Adversarial Committee Debate */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* The Catalyst */}
        <div className="surface-card p-5">
          <div className="flex items-center justify-between hairline-b pb-3">
            <div>
              <div className="font-mono-num text-[11px] uppercase text-[var(--state-pos)]">
                Analyst 01 · Growth Case
              </div>
              <h3 className="text-sm font-medium text-[var(--text-primary)]">The Catalyst</h3>
            </div>
            {run.catalyst.upside_thin && (
              <span className="chip px-2 py-0.5 font-mono-num text-[11px] text-[var(--text-muted)]">
                UPSIDE THIN
              </span>
            )}
          </div>
          <p className="mt-3 text-xs leading-relaxed text-[var(--text-muted)]">
            {run.catalyst.summary}
          </p>
          <div className="mt-3 space-y-2.5">
            {run.catalyst.claims.map((claim) => {
              const struck = rulingByClaim.get(claim.claim_id)?.status === 'STRUCK_FROM_RECORD'
              return (
                <div key={claim.claim_id} className="subtle-card p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-num text-[11px] text-[var(--text-muted)]">
                      {claim.claim_id}
                    </span>
                    {struck && (
                      <span className="font-mono-num text-[10px] text-[var(--state-neg)]">
                        STRUCK
                      </span>
                    )}
                  </div>
                  <p
                    className={`mt-1 leading-relaxed ${
                      struck ? 'line-through text-[var(--text-muted)]' : 'text-[var(--text-primary)]'
                    }`}
                  >
                    {claim.statement}
                  </p>
                  {claim.cited_chunk_ids.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {claim.cited_chunk_ids.map((cid) => (
                        <button
                          key={cid}
                          type="button"
                          onClick={() => onOpenEvidence(cid)}
                          className="chip bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono-num text-[10px] text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                        >
                          [{cid}]
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>

        {/* The Forensic */}
        <div className="surface-card p-5">
          <div className="flex items-center justify-between hairline-b pb-3">
            <div>
              <div className="font-mono-num text-[11px] uppercase text-[var(--state-neg)]">
                Analyst 02 · Risk Case
              </div>
              <h3 className="text-sm font-medium text-[var(--text-primary)]">The Forensic</h3>
            </div>
            <span className="font-mono-num text-[11px] text-[var(--text-muted)]">
              {run.forensic.claims.length} flags
            </span>
          </div>
          <p className="mt-3 text-xs leading-relaxed text-[var(--text-muted)]">
            {run.forensic.summary}
          </p>
          <div className="mt-3 space-y-2.5">
            {run.forensic.claims.map((claim) => {
              const struck = rulingByClaim.get(claim.claim_id)?.status === 'STRUCK_FROM_RECORD'
              return (
                <div key={claim.claim_id} className="subtle-card p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-num text-[11px] text-[var(--text-muted)]">
                      {claim.claim_id}
                    </span>
                    {struck && (
                      <span className="font-mono-num text-[10px] text-[var(--state-neg)]">
                        STRUCK
                      </span>
                    )}
                  </div>
                  <p
                    className={`mt-1 leading-relaxed ${
                      struck ? 'line-through text-[var(--text-muted)]' : 'text-[var(--text-primary)]'
                    }`}
                  >
                    {claim.statement}
                  </p>
                  {claim.cited_chunk_ids.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {claim.cited_chunk_ids.map((cid) => (
                        <button
                          key={cid}
                          type="button"
                          onClick={() => onOpenEvidence(cid)}
                          className="chip bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono-num text-[10px] text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                        >
                          [{cid}]
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>

        {/* The Red-Teamer */}
        <div className="surface-card p-5">
          <div className="flex items-center justify-between hairline-b pb-3">
            <div>
              <div className="font-mono-num text-[11px] uppercase text-[var(--text-muted)]">
                Auditor 03 · Evidence Firewall
              </div>
              <h3 className="text-sm font-medium text-[var(--text-primary)]">The Red-Teamer</h3>
            </div>
            <span className="font-mono-num text-[11px] text-[var(--text-muted)]">
              {run.red_team.rulings.length} audited
            </span>
          </div>
          <p className="mt-3 text-xs leading-relaxed text-[var(--text-muted)]">
            {run.red_team.summary}
          </p>

          {run.red_team.security_warnings.length > 0 && (
            <div className="mt-3 subtle-card p-3 text-xs text-[var(--state-neg)]">
              <div className="flex items-center gap-1.5 font-medium">
                <AlertTriangle className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Blocked Manipulation Warnings</span>
              </div>
              <ul className="mt-1 space-y-1">
                {run.red_team.security_warnings.map((w, i) => (
                  <li key={i}>• {w}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="mt-3 space-y-2">
            {run.red_team.rulings.map((ruling) => {
              const isStruck = ruling.status === 'STRUCK_FROM_RECORD'
              return (
                <div key={ruling.claim_id} className="subtle-card p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-num text-[11px] text-[var(--text-primary)]">
                      {ruling.claim_id} ({ruling.agent_role})
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 font-mono-num text-[10px] font-medium ${
                        isStruck ? 'text-[var(--state-neg)]' : 'text-[var(--state-pos)]'
                      }`}
                    >
                      {isStruck ? (
                        <XCircle className="h-3 w-3" strokeWidth={1.75} />
                      ) : (
                        <CheckCircle2 className="h-3 w-3" strokeWidth={1.75} />
                      )}
                      {isStruck ? 'STRUCK FROM RECORD' : 'SURVIVED'}
                    </span>
                  </div>
                  <p className="mt-1 text-[var(--text-muted)]">{ruling.reason}</p>
                </div>
              )
            })}
          </div>
        </div>
      </section>
    </div>
  )
}
