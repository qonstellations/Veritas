import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, X, XCircle } from 'lucide-react'
import type { EvidenceChunk, ResearchRunResult } from '../types/veritas'
import { TooltipTerm } from './TooltipTerm'

interface InspectorDrawerProps {
  run: ResearchRunResult | null
  initialTab?: DrawerTab
  initialChunkId?: string | null
  onClose: () => void
}

type DrawerTab = 'verdict' | 'debate' | 'evidence'

function formatSignedPct(val: number | null): string {
  if (val === null || val === undefined) return '—'
  const sign = val > 0 ? '+' : ''
  return `${sign}${val.toFixed(2)}%`
}

export function InspectorDrawer({
  run,
  initialTab = 'verdict',
  initialChunkId = null,
  onClose,
}: InspectorDrawerProps) {
  const [tab, setTab] = useState<DrawerTab>(initialTab)
  const [highlightedChunkId, setHighlightedChunkId] = useState<string | null>(initialChunkId)

  useEffect(() => {
    if (!run) return
    setTab(initialTab)
    setHighlightedChunkId(initialChunkId)
  }, [run, initialTab, initialChunkId])

  useEffect(() => {
    if (!run) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [run, onClose])

  if (!run) return null

  const openCitation = (chunkId: string) => {
    setHighlightedChunkId(chunkId)
    setTab('evidence')
  }

  const rulingByClaim = new Map(run.red_team.rulings.map((r) => [r.claim_id, r]))
  const pm = run.quant_snapshot.price_metrics
  const fund = run.quant_snapshot.fundamentals

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/35"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={`${run.ticker} research inspector`}
    >
      <aside
        className="flex h-full w-full max-w-2xl flex-col bg-[var(--bg-surface)] hairline-l"
        style={{ overscrollBehavior: 'contain' }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 hairline-b px-6 py-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-medium text-[var(--text-primary)]">{run.ticker}</h2>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-xs text-[var(--text-muted)]">
                {run.quant_snapshot.sector}
              </span>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-xs text-[var(--text-muted)]">
                as_of {run.as_of}
              </span>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-xs text-[var(--text-muted)]">
                src:{run.quant_snapshot.source}
              </span>
            </div>
            <p className="mt-1 font-mono-num text-xs text-[var(--text-muted)]">
              {run.chair.direction} · {run.chair.probability_pct}% ({run.chair.horizon_weeks}w) ·
              Citations {run.citation_report.citation_accuracy_pct.toFixed(0)}%
            </p>
          </div>
          <button
            type="button"
            aria-label="Close inspector"
            onClick={onClose}
            className="btn-ghost p-1.5"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex gap-1 hairline-b bg-[var(--bg-subtle)] px-6 py-2">
          {(['verdict', 'debate', 'evidence'] as DrawerTab[]).map((key) => {
            const active = tab === key
            const label =
              key === 'verdict'
                ? 'Verdict'
                : key === 'debate'
                  ? `Debate (${run.catalyst.claims.length + run.forensic.claims.length})`
                  : `Evidence (${run.evidence_chunks.length})`
            return (
              <button
                key={key}
                type="button"
                onClick={() => setTab(key)}
                className={`rounded-[6px] px-3 py-1.5 text-xs font-medium ${
                  active
                    ? 'bg-[var(--bg-surface)] text-[var(--text-primary)] hairline'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                {label}
              </button>
            )
          })}
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-5">
          {tab === 'verdict' && (
            <>
              <div className="surface-card p-4">
                <div className="flex items-center justify-between">
                  <span className="font-mono-num text-xs uppercase text-[var(--text-muted)]">
                    The Chair (CIO) · Retail Synthesis
                  </span>
                  <span
                    className={`font-mono-num text-xs font-medium ${
                      run.chair.direction === 'OUTPERFORM'
                        ? 'text-[var(--state-pos)]'
                        : run.chair.direction === 'UNDERPERFORM'
                          ? 'text-[var(--state-neg)]'
                          : 'text-[var(--text-muted)]'
                    }`}
                  >
                    {run.chair.direction} · {run.chair.probability_pct}%
                  </span>
                </div>
                <p className="mt-2 text-sm leading-relaxed text-[var(--text-primary)]">
                  {run.chair.plain_english_summary}
                </p>
                <p className="mt-2 font-mono-num text-xs text-[var(--text-muted)]">
                  {run.chair.forecast_statement}
                </p>
              </div>

              {/* Quant snapshot grid with plain-English tooltips */}
              <div>
                <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                  Deterministic QuantSnapshot
                </h3>
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">Last Close</div>
                    <div className="mt-1 font-mono-num text-sm text-[var(--text-primary)]">
                      ₹{pm.last_close.toFixed(2)}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">
                      <TooltipTerm
                        label="vs Nifty 50 (3M)"
                        explanation="3-month stock return minus Nifty 50 index return over the same window."
                      />
                    </div>
                    <div
                      className={`mt-1 font-mono-num text-sm ${
                        (pm.vs_nifty50_3m_pct ?? 0) >= 0
                          ? 'text-[var(--state-pos)]'
                          : 'text-[var(--state-neg)]'
                      }`}
                    >
                      {formatSignedPct(pm.vs_nifty50_3m_pct)}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">
                      <TooltipTerm
                        label="30D Volatility"
                        explanation="Annualized daily price swing; higher percentages mean bumpier rides."
                      />
                    </div>
                    <div className="mt-1 font-mono-num text-sm text-[var(--text-primary)]">
                      {pm.annualized_volatility_30d !== null
                        ? `${pm.annualized_volatility_30d.toFixed(1)}%`
                        : '—'}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">
                      <TooltipTerm
                        label="Volume Ratio"
                        explanation="Latest daily volume divided by 20-day average volume."
                      />
                    </div>
                    <div className="mt-1 font-mono-num text-sm text-[var(--text-primary)]">
                      {pm.volume_ratio_20d !== null ? `${pm.volume_ratio_20d.toFixed(2)}x` : '—'}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">
                      <TooltipTerm
                        label="P/E Ratio"
                        explanation="Rupees paid per ₹1 of annual company profit."
                      />
                    </div>
                    <div className="mt-1 font-mono-num text-sm text-[var(--text-primary)]">
                      {fund.pe_ratio !== null ? fund.pe_ratio.toFixed(1) : '—'}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">YoY Rev / Net Margin</div>
                    <div className="mt-1 font-mono-num text-sm text-[var(--text-primary)]">
                      {formatSignedPct(fund.revenue_growth_yoy_pct)} /{' '}
                      {fund.net_margin_pct !== null ? `${fund.net_margin_pct.toFixed(1)}%` : '—'}
                    </div>
                  </div>
                </div>
              </div>

              {/* Invalidation triggers */}
              <div className="surface-card p-4">
                <h3 className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                  Thesis Invalidation Triggers
                </h3>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-sm text-[var(--text-primary)]">
                  {run.chair.invalidation_triggers.map((trig, idx) => (
                    <li key={idx}>{trig}</li>
                  ))}
                </ul>
              </div>

              {/* Citations used */}
              {run.chair.cited_chunk_ids.length > 0 && (
                <div>
                  <div className="mb-1.5 text-xs text-[var(--text-muted)]">
                    Verified Supporting Passages
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {run.chair.cited_chunk_ids.map((cid) => (
                      <button
                        key={cid}
                        type="button"
                        onClick={() => openCitation(cid)}
                        className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-xs text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                      >
                        [{cid}]
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="subtle-card p-3 text-xs leading-relaxed text-[var(--text-muted)]">
                {run.chair.disclosures.join(' ')}
              </div>
            </>
          )}

          {tab === 'debate' && (
            <div className="space-y-4">
              {/* Red-Team summary */}
              <div className="subtle-card p-4">
                <div className="flex items-center justify-between">
                  <span className="font-mono-num text-xs uppercase text-[var(--text-muted)]">
                    The Red-Teamer · Hostile Audit
                  </span>
                  <span className="font-mono-num text-xs text-[var(--text-muted)]">
                    Struck: {run.red_team.rejected_claim_ids.length}
                  </span>
                </div>
                <p className="mt-1.5 text-sm text-[var(--text-primary)]">{run.red_team.summary}</p>
                {run.red_team.security_warnings.length > 0 && (
                  <div className="mt-2 space-y-1">
                    {run.red_team.security_warnings.map((w, idx) => (
                      <div
                        key={idx}
                        className="flex items-start gap-1.5 text-xs text-[var(--state-neg)]"
                      >
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                        <span>{w}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Catalyst */}
              <div className="surface-card p-4">
                <div className="font-mono-num text-xs uppercase text-[var(--text-muted)]">
                  The Catalyst · Institutional Growth
                </div>
                <p className="mt-1.5 text-sm text-[var(--text-primary)]">{run.catalyst.summary}</p>
                <div className="mt-3 space-y-2.5">
                  {run.catalyst.claims.map((claim) => {
                    const ruling = rulingByClaim.get(claim.claim_id)
                    const struck = ruling?.status === 'STRUCK_FROM_RECORD'
                    return (
                      <div key={claim.claim_id} className="subtle-card p-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono-num text-xs text-[var(--text-muted)]">
                            {claim.claim_id}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 font-mono-num text-xs ${
                              struck ? 'text-[var(--state-neg)]' : 'text-[var(--state-pos)]'
                            }`}
                          >
                            {struck ? (
                              <XCircle className="h-3.5 w-3.5" />
                            ) : (
                              <CheckCircle2 className="h-3.5 w-3.5" />
                            )}
                            {struck ? 'STRUCK FROM RECORD' : 'UPHELD'}
                          </span>
                        </div>
                        <p
                          className={`mt-1 text-sm ${
                            struck
                              ? 'line-through text-[var(--text-muted)]'
                              : 'text-[var(--text-primary)]'
                          }`}
                        >
                          {claim.statement}
                        </p>
                        {ruling && (
                          <p className="mt-1 text-xs text-[var(--text-muted)]">{ruling.reason}</p>
                        )}
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {claim.cited_chunk_ids.map((cid) => (
                            <button
                              key={cid}
                              type="button"
                              onClick={() => openCitation(cid)}
                              className="chip bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono-num text-[11px] text-[var(--text-primary)]"
                            >
                              [{cid}]
                            </button>
                          ))}
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>

              {/* Forensic */}
              <div className="surface-card p-4">
                <div className="font-mono-num text-xs uppercase text-[var(--text-muted)]">
                  The Forensic · Short-Seller & Accounting Audit
                </div>
                <p className="mt-1.5 text-sm text-[var(--text-primary)]">{run.forensic.summary}</p>
                <div className="mt-3 space-y-2.5">
                  {run.forensic.claims.map((claim) => {
                    const ruling = rulingByClaim.get(claim.claim_id)
                    const struck = ruling?.status === 'STRUCK_FROM_RECORD'
                    return (
                      <div key={claim.claim_id} className="subtle-card p-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono-num text-xs text-[var(--text-muted)]">
                            {claim.claim_id}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 font-mono-num text-xs ${
                              struck ? 'text-[var(--state-neg)]' : 'text-[var(--state-pos)]'
                            }`}
                          >
                            {struck ? (
                              <XCircle className="h-3.5 w-3.5" />
                            ) : (
                              <CheckCircle2 className="h-3.5 w-3.5" />
                            )}
                            {struck ? 'STRUCK FROM RECORD' : 'UPHELD'}
                          </span>
                        </div>
                        <p
                          className={`mt-1 text-sm ${
                            struck
                              ? 'line-through text-[var(--text-muted)]'
                              : 'text-[var(--text-primary)]'
                          }`}
                        >
                          {claim.statement}
                        </p>
                        {ruling && (
                          <p className="mt-1 text-xs text-[var(--text-muted)]">{ruling.reason}</p>
                        )}
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {claim.cited_chunk_ids.map((cid) => (
                            <button
                              key={cid}
                              type="button"
                              onClick={() => openCitation(cid)}
                              className="chip bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono-num text-[11px] text-[var(--text-primary)]"
                            >
                              [{cid}]
                            </button>
                          ))}
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>
            </div>
          )}

          {tab === 'evidence' && (
            <div className="space-y-3">
              {run.evidence_chunks.map((chunk: EvidenceChunk) => {
                const isHighlighted = highlightedChunkId === chunk.chunk_id
                const isQuarantined = chunk.security_flags.length > 0
                return (
                  <div
                    key={chunk.chunk_id}
                    className={`surface-card p-4 ${
                      isHighlighted ? 'outline outline-1 outline-[var(--text-primary)]' : ''
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-num text-xs font-medium text-[var(--text-primary)]">
                        [{chunk.chunk_id}]
                      </span>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`chip px-2 py-0.5 font-mono-num text-[11px] ${
                            chunk.source_tier === 'tier_1_verified'
                              ? 'text-[var(--state-pos)]'
                              : chunk.source_tier === 'tier_3_unverified'
                                ? 'text-[var(--state-neg)]'
                                : 'text-[var(--text-muted)]'
                          }`}
                        >
                          {chunk.source_tier}
                        </span>
                        {chunk.security_flags.map((flag) => (
                          <span
                            key={flag}
                            className="chip px-2 py-0.5 font-mono-num text-[11px] text-[var(--state-neg)]"
                          >
                            {flag}
                          </span>
                        ))}
                      </div>
                    </div>
                    <h4 className="mt-2 text-sm font-medium text-[var(--text-primary)]">
                      {chunk.title}
                    </h4>
                    <div className="mt-0.5 font-mono-num text-[11px] text-[var(--text-muted)]">
                      {chunk.source_name} · {chunk.published_at.slice(0, 10)} · {chunk.ingested_via}
                    </div>
                    <p
                      className={`mt-2 text-sm leading-relaxed ${
                        isQuarantined ? 'text-[var(--text-muted)]' : 'text-[var(--text-primary)]'
                      }`}
                    >
                      {chunk.passage_text}
                    </p>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </aside>
    </div>
  )
}
