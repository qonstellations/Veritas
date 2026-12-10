import { AlertTriangle, CheckCircle2, FileSearch, ShieldAlert, XCircle } from 'lucide-react'
import type { EvidenceChunk, ResearchRunResult } from '../types/veritas'
import {
  buildCitationIndexMap,
  cleanTicker,
  formatAsOfDate,
  formatClaimLabel,
  formatClaimStatus,
  formatDataSource,
  formatDirectionHero,
  formatForecastSubtitle,
  formatINR,
  formatINRWhole,
  formatVolatilityLabel,
  formatVsNifty,
  humanizeProse,
} from '../utils/displayFormatters'
import { SourceCitationChips } from './SourceCitationChips'
import { TooltipTerm } from './TooltipTerm'

interface ResearchVerdictPanelProps {
  run: ResearchRunResult
  companyName: string
  onOpenEvidence: (chunkId?: string) => void
  onOpenShock: () => void
}

function formatSignedPct(val: number | null): string {
  if (val === null || val === undefined) return '—'
  const sign = val > 0 ? '+' : ''
  return `${sign}${val.toFixed(1)}%`
}

export function ResearchVerdictPanel({
  run,
  companyName,
  onOpenEvidence,
  onOpenShock,
}: ResearchVerdictPanelProps) {
  const pos = run.portfolio_allocation.positions[0]
  const pm = run.quant_snapshot.price_metrics
  const fund = run.quant_snapshot.fundamentals
  const struckCount = run.red_team.rejected_claim_ids.length
  const rulingByClaim = new Map(run.red_team.rulings.map((r) => [r.claim_id, r]))
  const citationMap = buildCitationIndexMap(run.evidence_chunks)
  const chunksById = new Map<string, EvidenceChunk>(
    run.evidence_chunks.map((c) => [c.chunk_id, c]),
  )

  const claimLabelById = new Map<string, string>()
  run.catalyst.claims.forEach((c, i) => claimLabelById.set(c.claim_id, formatClaimLabel(c.claim_id, i)))
  run.forensic.claims.forEach((c, i) => claimLabelById.set(c.claim_id, formatClaimLabel(c.claim_id, i)))

  const prob = Math.max(0, Math.min(100, run.chair.probability_pct))
  const decisionText = formatDirectionHero(run.chair.direction)
  const isBuy = run.chair.direction === 'OUTPERFORM'
  const isWait = run.chair.direction === 'NEUTRAL'
  const decisionColor = isBuy
    ? 'text-[var(--state-pos)]'
    : isWait
      ? 'text-[var(--text-primary)]'
      : 'text-[var(--state-neg)]'

  return (
    <div className="space-y-6">
      {/* 1. HERO OUTPUT: Decision + Probability Percentage + Horizontal Scale + Practice Size */}
      <section className="surface-card p-6">
        <div className="flex flex-wrap items-center justify-between gap-2 hairline-b pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-[var(--text-muted)]">Final Verdict</span>
            <span className="chip bg-[var(--bg-subtle)] px-2.5 py-0.5 text-xs font-medium text-[var(--text-primary)]">
              {companyName}
              <span className="ml-1.5 font-mono-num text-[var(--text-muted)]">
                {cleanTicker(run.ticker)}
              </span>
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs text-[var(--text-muted)]">
            <span>{formatAsOfDate(run.as_of)}</span>
            <span>·</span>
            <span>{formatDataSource(run.quant_snapshot.source, Boolean(run.sim_cache_hit))}</span>
          </div>
        </div>

        <div className="mt-5 grid grid-cols-1 items-stretch gap-5 lg:grid-cols-12">
          {/* Primary Hero Block: Probability % + Decision + Horizontal Scale */}
          <div className="lg:col-span-8 flex flex-col justify-between">
            <div>
              <div className="flex flex-wrap items-baseline gap-4">
                <span
                  className={`font-mono-num text-5xl font-medium tracking-[-0.03em] sm:text-6xl ${decisionColor}`}
                >
                  {prob}%
                </span>
                <div>
                  <span
                    className={`chip inline-block bg-[var(--bg-subtle)] px-3 py-1 text-base font-medium ${decisionColor}`}
                  >
                    {decisionText}
                  </span>
                  <p className="mt-1.5 text-sm text-[var(--text-primary)]">
                    {formatForecastSubtitle(
                      run.chair.direction,
                      prob,
                      run.chair.horizon_weeks,
                    )}
                  </p>
                </div>
              </div>

              {/* Clean Horizontal Probability Scale (<45% Skip · 45–54% Wait · 55%+ Buy) */}
              <div className="mt-5">
                <div className="relative h-2.5 w-full overflow-hidden rounded-[4px] bg-[var(--bg-subtle)] hairline">
                  <div className="flex h-full w-full">
                    <div className="h-full border-r border-[var(--border)] bg-[var(--state-neg)]/15" style={{ width: '45%' }} />
                    <div className="h-full border-r border-[var(--border)] bg-[var(--text-muted)]/15" style={{ width: '10%' }} />
                    <div className="h-full bg-[var(--state-pos)]/18" style={{ width: '45%' }} />
                  </div>
                  <div
                    aria-label={`Exact probability marker at ${prob}%`}
                    className="absolute top-0 bottom-0 w-1 -translate-x-1/2 bg-[var(--text-primary)]"
                    style={{ left: `${prob}%` }}
                  />
                </div>
                <div className="mt-1.5 flex justify-between font-mono-num text-[11px] text-[var(--text-muted)]">
                  <span>0% · &lt;45% Skip</span>
                  <span>45–54% Wait</span>
                  <span>55%+ Buy · 100%</span>
                </div>
              </div>
            </div>
          </div>

          {/* Paired Practice Allocation Card */}
          <div className="lg:col-span-4 subtle-card flex flex-col justify-between p-4">
            <div>
              <div className="text-xs text-[var(--text-muted)]">
                Safe Practice Allocation (of {formatINRWhole(1_000_000)})
              </div>
              <div className="mt-2 font-mono-num text-3xl font-medium text-[var(--text-primary)]">
                {pos && pos.action === 'ALLOCATE' ? formatINRWhole(pos.allocation_inr) : '₹0'}
              </div>
              <div className="mt-1 text-xs text-[var(--text-muted)]">
                {pos && pos.action === 'ALLOCATE'
                  ? `${(pos.weight * 100).toFixed(1)}% of practice budget (20% safety cap)`
                  : 'Kept in cash — not risked on this setup'}
              </div>
            </div>

            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => onOpenEvidence()}
                className="btn-ghost inline-flex flex-1 items-center justify-center gap-1.5 bg-[var(--bg-surface)] px-3 py-2 text-xs"
              >
                <FileSearch className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>
                  Read {run.evidence_chunks.length} Sources
                  {run.total_sources_fetched && run.total_sources_fetched > run.evidence_chunks.length
                    ? ` (of ${run.total_sources_fetched})`
                    : ''}
                </span>
              </button>
              <button
                type="button"
                onClick={onOpenShock}
                className="btn-ink inline-flex flex-1 items-center justify-center gap-1.5 px-3 py-2 text-xs"
              >
                <ShieldAlert className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Test a News Event</span>
              </button>
            </div>
          </div>
        </div>

        {/* Summary & What Could Change Our Mind */}
        <div className="mt-6 grid grid-cols-1 gap-6 hairline-t pt-5 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <h3 className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
              Why we think this
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-[var(--text-primary)]">
              {humanizeProse(run.chair.plain_english_summary, citationMap)}
            </p>

            {run.chair.cited_chunk_ids.length > 0 && (
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <span className="text-xs text-[var(--text-muted)]">Key sources cited:</span>
                <SourceCitationChips
                  chunkIds={run.chair.cited_chunk_ids}
                  chunksById={chunksById}
                  citationMap={citationMap}
                  onInspectInDrawer={(cid) => onOpenEvidence(cid)}
                />
              </div>
            )}
          </div>

          <div className="lg:col-span-4 subtle-card p-4">
            <div className="text-xs font-medium text-[var(--text-primary)]">
              What would change our mind?
            </div>
            <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-[var(--text-muted)]">
              {run.chair.invalidation_triggers.map((trig, idx) => (
                <li key={idx}>• {humanizeProse(trig, citationMap)}</li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      {/* 2. The Numbers */}
      <section>
        <h3 className="mb-2.5 text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
          The Numbers
        </h3>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">Share Price</div>
            <div className="mt-1 font-mono-num text-lg text-[var(--text-primary)]">
              {formatINR(pm.last_close)}
            </div>
            <div className="mt-1 text-[11px] text-[var(--text-muted)]">Latest closing price</div>
          </div>

          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">
              <TooltipTerm
                label="vs. Nifty 50"
                explanation="Compares this stock's 3-month return against India's top 50 stock index."
              />
            </div>
            <div
              className={`mt-1 text-sm font-medium ${
                (pm.vs_nifty50_3m_pct ?? 0) >= 0
                  ? 'text-[var(--state-pos)]'
                  : 'text-[var(--state-neg)]'
              }`}
            >
              {formatVsNifty(pm.vs_nifty50_3m_pct)}
            </div>
            <div className="mt-1 text-[11px] text-[var(--text-muted)]">3-month comparison</div>
          </div>

          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">
              <TooltipTerm
                label="Price Swings"
                explanation="How bumpy the share price has been over the last 30 days."
              />
            </div>
            <div className="mt-1 text-sm font-medium text-[var(--text-primary)]">
              {formatVolatilityLabel(pm.annualized_volatility_30d)}
            </div>
            <div className="mt-1 text-[11px] text-[var(--text-muted)]">30-day movement</div>
          </div>

          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">
              <TooltipTerm
                label="Price vs. Profit"
                explanation="P/E Ratio: how many rupees you pay for ₹1 of yearly company profit."
              />
            </div>
            <div className="mt-1 font-mono-num text-lg text-[var(--text-primary)]">
              {fund.pe_ratio !== null ? `${fund.pe_ratio.toFixed(1)}x` : '—'}
            </div>
            <div className="mt-1 text-[11px] text-[var(--text-muted)]">Valuation multiple</div>
          </div>

          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">Sales Growth</div>
            <div className="mt-1 font-mono-num text-lg text-[var(--text-primary)]">
              {formatSignedPct(fund.revenue_growth_yoy_pct)}
            </div>
            <div className="mt-1 text-[11px] text-[var(--text-muted)]">
              Profit margin{' '}
              {fund.net_margin_pct !== null ? `${fund.net_margin_pct.toFixed(1)}%` : '—'}
            </div>
          </div>

          <div className="surface-card p-3.5">
            <div className="text-xs text-[var(--text-muted)]">Claims Checked</div>
            <div
              className={`mt-1 font-mono-num text-lg ${
                run.citation_report.passed ? 'text-[var(--state-pos)]' : 'text-[var(--state-neg)]'
              }`}
            >
              {run.citation_report.citation_accuracy_pct.toFixed(0)}%
            </div>
            <div className="mt-1 text-[11px] text-[var(--text-muted)]">
              {struckCount === 0 ? 'All claims sourced' : `${struckCount} weak claim ignored`}
            </div>
          </div>
        </div>
      </section>

      {/* 3. Both Sides of the Story */}
      <section>
        <h3 className="mb-2.5 text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
          Both Sides of the Story
        </h3>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          {/* Case to Buy */}
          <div className="surface-card p-5">
            <div className="flex items-center justify-between hairline-b pb-3">
              <div>
                <div className="text-[11px] font-medium text-[var(--state-pos)]">Case to Buy</div>
                <h4 className="text-sm font-medium text-[var(--text-primary)]">The Catalyst</h4>
              </div>
              {run.catalyst.upside_thin && (
                <span className="chip px-2 py-0.5 text-[11px] text-[var(--text-muted)]">
                  Limited Upside
                </span>
              )}
            </div>
            <p className="mt-3 text-xs leading-relaxed text-[var(--text-muted)]">
              {humanizeProse(run.catalyst.summary, citationMap)}
            </p>
            <div className="mt-3 space-y-2.5">
              {run.catalyst.claims.map((claim, idx) => {
                const struck = rulingByClaim.get(claim.claim_id)?.status === 'STRUCK_FROM_RECORD'
                return (
                  <div key={claim.claim_id} className="subtle-card p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-[var(--text-muted)]">
                        {formatClaimLabel(claim.claim_id, idx)}
                      </span>
                      {struck && (
                        <span className="text-[11px] font-medium text-[var(--state-neg)]">
                          Ignored
                        </span>
                      )}
                    </div>
                    <p
                      className={`mt-1 leading-relaxed ${
                        struck ? 'line-through text-[var(--text-muted)]' : 'text-[var(--text-primary)]'
                      }`}
                    >
                      {humanizeProse(claim.statement, citationMap)}
                    </p>
                    {claim.cited_chunk_ids.length > 0 && (
                      <div className="mt-2">
                        <SourceCitationChips
                          chunkIds={claim.cited_chunk_ids}
                          chunksById={chunksById}
                          citationMap={citationMap}
                          onInspectInDrawer={(cid) => onOpenEvidence(cid)}
                        />
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </div>

          {/* Case to Skip */}
          <div className="surface-card p-5">
            <div className="flex items-center justify-between hairline-b pb-3">
              <div>
                <div className="text-[11px] font-medium text-[var(--state-neg)]">Case to Skip</div>
                <h4 className="text-sm font-medium text-[var(--text-primary)]">The Forensic</h4>
              </div>
              <span className="text-[11px] text-[var(--text-muted)]">
                {run.forensic.claims.length} risks found
              </span>
            </div>
            <p className="mt-3 text-xs leading-relaxed text-[var(--text-muted)]">
              {humanizeProse(run.forensic.summary, citationMap)}
            </p>
            <div className="mt-3 space-y-2.5">
              {run.forensic.claims.map((claim, idx) => {
                const struck = rulingByClaim.get(claim.claim_id)?.status === 'STRUCK_FROM_RECORD'
                return (
                  <div key={claim.claim_id} className="subtle-card p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-[var(--text-muted)]">
                        {formatClaimLabel(claim.claim_id, idx)}
                      </span>
                      {struck && (
                        <span className="text-[11px] font-medium text-[var(--state-neg)]">
                          Ignored
                        </span>
                      )}
                    </div>
                    <p
                      className={`mt-1 leading-relaxed ${
                        struck ? 'line-through text-[var(--text-muted)]' : 'text-[var(--text-primary)]'
                      }`}
                    >
                      {humanizeProse(claim.statement, citationMap)}
                    </p>
                    {claim.cited_chunk_ids.length > 0 && (
                      <div className="mt-2">
                        <SourceCitationChips
                          chunkIds={claim.cited_chunk_ids}
                          chunksById={chunksById}
                          citationMap={citationMap}
                          onInspectInDrawer={(cid) => onOpenEvidence(cid)}
                        />
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </div>

          {/* Fact-Check */}
          <div className="surface-card p-5">
            <div className="flex items-center justify-between hairline-b pb-3">
              <div>
                <div className="text-[11px] font-medium text-[var(--text-muted)]">Fact-Check</div>
                <h4 className="text-sm font-medium text-[var(--text-primary)]">The Red-Teamer</h4>
              </div>
              <span className="text-[11px] text-[var(--text-muted)]">
                {run.red_team.rulings.length} checked
              </span>
            </div>
            <p className="mt-3 text-xs leading-relaxed text-[var(--text-muted)]">
              {humanizeProse(run.red_team.summary, citationMap)}
            </p>

            {run.red_team.security_warnings.length > 0 && (
              <div className="mt-3 subtle-card p-3 text-xs text-[var(--state-neg)]">
                <div className="flex items-center gap-1.5 font-medium">
                  <AlertTriangle className="h-3.5 w-3.5" strokeWidth={1.75} />
                  <span>Blocked Attempts</span>
                </div>
                <ul className="mt-1 space-y-1">
                  {run.red_team.security_warnings.map((w, i) => (
                    <li key={i}>• {humanizeProse(w, citationMap)}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="mt-3 space-y-2">
              {run.red_team.rulings.map((ruling) => {
                const isStruck = ruling.status === 'STRUCK_FROM_RECORD'
                const label = claimLabelById.get(ruling.claim_id) ?? 'Claim'
                const side = ruling.agent_role === 'catalyst' ? 'Case to Buy' : 'Case to Skip'
                return (
                  <div key={ruling.claim_id} className="subtle-card p-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-[var(--text-primary)]">
                        {label} · {side}
                      </span>
                      <span
                        className={`inline-flex items-center gap-1 text-[11px] font-medium ${
                          isStruck ? 'text-[var(--state-neg)]' : 'text-[var(--state-pos)]'
                        }`}
                      >
                        {isStruck ? (
                          <XCircle className="h-3 w-3" strokeWidth={1.75} />
                        ) : (
                          <CheckCircle2 className="h-3 w-3" strokeWidth={1.75} />
                        )}
                        {formatClaimStatus(ruling.status)}
                      </span>
                    </div>
                    <p className="mt-1 text-[var(--text-muted)]">
                      {humanizeProse(ruling.reason, citationMap)}
                    </p>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </section>
    </div>
  )
}
