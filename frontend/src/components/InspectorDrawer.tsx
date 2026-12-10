import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, ExternalLink, X, XCircle } from 'lucide-react'
import type { EvidenceChunk, ResearchRunResult } from '../types/veritas'
import {
  buildCitationIndexMap,
  cleanTicker,
  formatAsOfDate,
  formatChunkOrigin,
  formatCitationNumber,
  formatClaimLabel,
  formatClaimStatus,
  formatDataSource,
  formatDateDDMMYYYY,
  formatDirectionShort,
  formatINR,
  formatSecurityFlag,
  formatSourceTier,
  formatVolatilityLabel,
  formatVsNifty,
  getSafeExternalUrl,
  humanizeProse,
} from '../utils/displayFormatters'
import { TooltipTerm } from './TooltipTerm'

interface InspectorDrawerProps {
  run: ResearchRunResult | null
  companyName: string
  initialTab?: DrawerTab
  initialChunkId?: string | null
  onClose: () => void
}

type DrawerTab = 'verdict' | 'debate' | 'evidence'

function formatSignedPct(val: number | null): string {
  if (val === null || val === undefined) return '—'
  const sign = val > 0 ? '+' : ''
  return `${sign}${val.toFixed(1)}%`
}

export function InspectorDrawer({
  run,
  companyName,
  initialTab = 'verdict',
  initialChunkId = null,
  onClose,
}: InspectorDrawerProps) {
  const [tab, setTab] = useState<DrawerTab>(initialTab)
  const [highlightedChunkId, setHighlightedChunkId] = useState<string | null>(initialChunkId)
  const [onlyCited, setOnlyCited] = useState(false)

  useEffect(() => {
    if (!run) return
    setTab(initialTab)
    setHighlightedChunkId(initialChunkId)
    setOnlyCited(false)
  }, [run, initialTab, initialChunkId])

  useEffect(() => {
    if (!run) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [run, onClose])

  useEffect(() => {
    if (tab !== 'evidence' || !highlightedChunkId) return
    const el = document.getElementById(`source-passage-${highlightedChunkId}`)
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    }
  }, [tab, highlightedChunkId])

  if (!run) return null

  const openCitation = (chunkId: string) => {
    setHighlightedChunkId(chunkId)
    setTab('evidence')
  }

  const rulingByClaim = new Map(run.red_team.rulings.map((r) => [r.claim_id, r]))
  const citationMap = buildCitationIndexMap(run.evidence_chunks)
  const citedChunkIds = new Set<string>([
    ...run.chair.cited_chunk_ids,
    ...run.catalyst.claims.flatMap((c) => c.cited_chunk_ids),
    ...run.forensic.claims.flatMap((c) => c.cited_chunk_ids),
  ])
  const visibleSources = onlyCited
    ? run.evidence_chunks.filter((c) => citedChunkIds.has(c.chunk_id))
    : run.evidence_chunks
  const pm = run.quant_snapshot.price_metrics
  const fund = run.quant_snapshot.fundamentals

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/35"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={`${companyName} research details`}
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
              <h2 className="text-lg font-medium text-[var(--text-primary)]">{companyName}</h2>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-xs text-[var(--text-muted)]">
                {cleanTicker(run.ticker)}
              </span>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 text-xs text-[var(--text-muted)]">
                {formatAsOfDate(run.as_of)}
              </span>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 text-xs text-[var(--text-muted)]">
                {formatDataSource(run.quant_snapshot.source, Boolean(run.sim_cache_hit))}
              </span>
            </div>
            <p className="mt-1 text-xs text-[var(--text-muted)]">
              Decision: {formatDirectionShort(run.chair.direction)} · {run.chair.probability_pct}%
              odds ({run.chair.horizon_weeks} weeks) · Sources verified{' '}
              {run.citation_report.citation_accuracy_pct.toFixed(0)}%
            </p>
          </div>
          <button
            type="button"
            aria-label="Close details"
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
                  ? `Both Sides (${run.catalyst.claims.length + run.forensic.claims.length})`
                  : run.total_sources_fetched &&
                      run.total_sources_fetched > run.evidence_chunks.length
                    ? `Sources (${run.evidence_chunks.length} of ${run.total_sources_fetched})`
                    : `Sources (${run.evidence_chunks.length})`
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
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {tab === 'verdict' && (
            <>
              <div className="surface-card p-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-[var(--text-muted)]">
                    Final Verdict · Plain English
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
                    {formatDirectionShort(run.chair.direction)} · {run.chair.probability_pct}%
                  </span>
                </div>
                <p className="mt-2 text-sm leading-relaxed text-[var(--text-primary)]">
                  {humanizeProse(run.chair.plain_english_summary, citationMap)}
                </p>
                <p className="mt-2 text-xs text-[var(--text-muted)]">
                  {humanizeProse(run.chair.forecast_statement, citationMap)}
                </p>
              </div>

              <div>
                <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                  The Numbers
                </h3>
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">Share Price</div>
                    <div className="mt-1 font-mono-num text-sm text-[var(--text-primary)]">
                      {formatINR(pm.last_close)}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">
                      <TooltipTerm
                        label="vs. Nifty 50"
                        explanation="3-month stock return compared to Nifty 50."
                      />
                    </div>
                    <div
                      className={`mt-1 text-xs font-medium ${
                        (pm.vs_nifty50_3m_pct ?? 0) >= 0
                          ? 'text-[var(--state-pos)]'
                          : 'text-[var(--state-neg)]'
                      }`}
                    >
                      {formatVsNifty(pm.vs_nifty50_3m_pct)}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">
                      <TooltipTerm
                        label="Price Swings"
                        explanation="How bumpy daily prices have been over 30 days."
                      />
                    </div>
                    <div className="mt-1 text-xs font-medium text-[var(--text-primary)]">
                      {formatVolatilityLabel(pm.annualized_volatility_30d)}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">
                      <TooltipTerm
                        label="Trading Activity"
                        explanation="Today's trading volume compared to the 20-day average."
                      />
                    </div>
                    <div className="mt-1 font-mono-num text-sm text-[var(--text-primary)]">
                      {pm.volume_ratio_20d !== null ? `${pm.volume_ratio_20d.toFixed(2)}x` : '—'}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">
                      <TooltipTerm
                        label="Price vs. Profit"
                        explanation="Rupees paid per ₹1 of annual company profit."
                      />
                    </div>
                    <div className="mt-1 font-mono-num text-sm text-[var(--text-primary)]">
                      {fund.pe_ratio !== null ? `${fund.pe_ratio.toFixed(1)}x` : '—'}
                    </div>
                  </div>
                  <div className="subtle-card p-3">
                    <div className="text-xs text-[var(--text-muted)]">Sales / Profit Margin</div>
                    <div className="mt-1 font-mono-num text-sm text-[var(--text-primary)]">
                      {formatSignedPct(fund.revenue_growth_yoy_pct)} /{' '}
                      {fund.net_margin_pct !== null ? `${fund.net_margin_pct.toFixed(1)}%` : '—'}
                    </div>
                  </div>
                </div>
              </div>

              <div className="surface-card p-4">
                <h3 className="text-xs font-medium uppercase tracking-wider text-[var(--text-muted)]">
                  What would change our mind?
                </h3>
                <ul className="mt-2 list-disc space-y-1 pl-4 text-sm text-[var(--text-primary)]">
                  {run.chair.invalidation_triggers.map((trig, idx) => (
                    <li key={idx}>{humanizeProse(trig, citationMap)}</li>
                  ))}
                </ul>
              </div>

              {run.chair.cited_chunk_ids.length > 0 && (
                <div>
                  <div className="mb-1.5 text-xs text-[var(--text-muted)]">Sources referenced</div>
                  <div className="flex flex-wrap gap-1.5">
                    {run.chair.cited_chunk_ids.map((cid) => (
                      <button
                        key={cid}
                        type="button"
                        onClick={() => openCitation(cid)}
                        className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-xs text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                      >
                        {formatCitationNumber(cid, citationMap)}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="subtle-card p-3 text-xs leading-relaxed text-[var(--text-muted)]">
                For learning only — uses practice money, not financial advice.
              </div>
            </>
          )}

          {tab === 'debate' && (
            <div className="space-y-4">
              <div className="subtle-card p-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-[var(--text-muted)]">
                    Fact-Check · The Red-Teamer
                  </span>
                  <span className="text-xs text-[var(--text-muted)]">
                    Ignored: {run.red_team.rejected_claim_ids.length}
                  </span>
                </div>
                <p className="mt-1.5 text-sm text-[var(--text-primary)]">
                  {humanizeProse(run.red_team.summary, citationMap)}
                </p>
                {run.red_team.security_warnings.length > 0 && (
                  <div className="mt-2 space-y-1">
                    {run.red_team.security_warnings.map((w, idx) => (
                      <div
                        key={idx}
                        className="flex items-start gap-1.5 text-xs text-[var(--state-neg)]"
                      >
                        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                        <span>{humanizeProse(w, citationMap)}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="surface-card p-4">
                <div className="text-xs font-medium text-[var(--state-pos)]">
                  Case to Buy · The Catalyst
                </div>
                <p className="mt-1.5 text-sm text-[var(--text-primary)]">
                  {humanizeProse(run.catalyst.summary, citationMap)}
                </p>
                <div className="mt-3 space-y-2.5">
                  {run.catalyst.claims.map((claim, idx) => {
                    const ruling = rulingByClaim.get(claim.claim_id)
                    const struck = ruling?.status === 'STRUCK_FROM_RECORD'
                    return (
                      <div key={claim.claim_id} className="subtle-card p-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-medium text-[var(--text-muted)]">
                            {formatClaimLabel(claim.claim_id, idx)}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 text-xs font-medium ${
                              struck ? 'text-[var(--state-neg)]' : 'text-[var(--state-pos)]'
                            }`}
                          >
                            {struck ? (
                              <XCircle className="h-3.5 w-3.5" />
                            ) : (
                              <CheckCircle2 className="h-3.5 w-3.5" />
                            )}
                            {formatClaimStatus(struck ? 'STRUCK_FROM_RECORD' : 'SURVIVED')}
                          </span>
                        </div>
                        <p
                          className={`mt-1 text-sm ${
                            struck
                              ? 'line-through text-[var(--text-muted)]'
                              : 'text-[var(--text-primary)]'
                          }`}
                        >
                          {humanizeProse(claim.statement, citationMap)}
                        </p>
                        {ruling && (
                          <p className="mt-1 text-xs text-[var(--text-muted)]">
                            {humanizeProse(ruling.reason, citationMap)}
                          </p>
                        )}
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {claim.cited_chunk_ids.map((cid) => (
                            <button
                              key={cid}
                              type="button"
                              onClick={() => openCitation(cid)}
                              className="chip bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono-num text-[11px] text-[var(--text-primary)]"
                            >
                              {formatCitationNumber(cid, citationMap)}
                            </button>
                          ))}
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>

              <div className="surface-card p-4">
                <div className="text-xs font-medium text-[var(--state-neg)]">
                  Case to Skip · The Forensic
                </div>
                <p className="mt-1.5 text-sm text-[var(--text-primary)]">
                  {humanizeProse(run.forensic.summary, citationMap)}
                </p>
                <div className="mt-3 space-y-2.5">
                  {run.forensic.claims.map((claim, idx) => {
                    const ruling = rulingByClaim.get(claim.claim_id)
                    const struck = ruling?.status === 'STRUCK_FROM_RECORD'
                    return (
                      <div key={claim.claim_id} className="subtle-card p-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-medium text-[var(--text-muted)]">
                            {formatClaimLabel(claim.claim_id, idx)}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 text-xs font-medium ${
                              struck ? 'text-[var(--state-neg)]' : 'text-[var(--state-pos)]'
                            }`}
                          >
                            {struck ? (
                              <XCircle className="h-3.5 w-3.5" />
                            ) : (
                              <CheckCircle2 className="h-3.5 w-3.5" />
                            )}
                            {formatClaimStatus(struck ? 'STRUCK_FROM_RECORD' : 'SURVIVED')}
                          </span>
                        </div>
                        <p
                          className={`mt-1 text-sm ${
                            struck
                              ? 'line-through text-[var(--text-muted)]'
                              : 'text-[var(--text-primary)]'
                          }`}
                        >
                          {humanizeProse(claim.statement, citationMap)}
                        </p>
                        {ruling && (
                          <p className="mt-1 text-xs text-[var(--text-muted)]">
                            {humanizeProse(ruling.reason, citationMap)}
                          </p>
                        )}
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {claim.cited_chunk_ids.map((cid) => (
                            <button
                              key={cid}
                              type="button"
                              onClick={() => openCitation(cid)}
                              className="chip bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono-num text-[11px] text-[var(--text-primary)]"
                            >
                              {formatCitationNumber(cid, citationMap)}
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
              <div className="flex flex-wrap items-center justify-between gap-2 pb-1">
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setOnlyCited(false)}
                    className={`chip px-2.5 py-1 text-xs ${
                      !onlyCited
                        ? 'bg-[var(--ink-btn-bg)] text-[var(--ink-btn-text)]'
                        : 'bg-[var(--bg-surface)] text-[var(--text-muted)]'
                    }`}
                  >
                    All Reviewed ({run.evidence_chunks.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setOnlyCited(true)}
                    className={`chip px-2.5 py-1 text-xs ${
                      onlyCited
                        ? 'bg-[var(--ink-btn-bg)] text-[var(--ink-btn-text)]'
                        : 'bg-[var(--bg-surface)] text-[var(--text-muted)]'
                    }`}
                  >
                    Cited in Debate ({citedChunkIds.size})
                  </button>
                </div>
                {run.total_sources_fetched && run.total_sources_fetched > run.evidence_chunks.length && (
                  <span className="text-[11px] text-[var(--text-muted)]">
                    Selected from {run.total_sources_fetched} sources scanned
                  </span>
                )}
              </div>

              {visibleSources.map((chunk: EvidenceChunk) => {
                const isHighlighted = highlightedChunkId === chunk.chunk_id
                const isQuarantined = chunk.security_flags.length > 0
                const isCited = citedChunkIds.has(chunk.chunk_id)
                const externalUrl = getSafeExternalUrl(chunk)
                return (
                  <div
                    key={chunk.chunk_id}
                    id={`source-passage-${chunk.chunk_id}`}
                    className={`surface-card p-4 ${
                      isHighlighted ? 'outline outline-1 outline-[var(--text-primary)]' : ''
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-xs font-medium text-[var(--text-primary)]">
                          {formatCitationNumber(chunk.chunk_id, citationMap)}
                        </span>
                        <span className="text-xs text-[var(--text-muted)]">
                          {formatChunkOrigin(chunk)}
                        </span>
                        {isCited && (
                          <span className="chip bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--text-primary)]">
                            Cited in Debate
                          </span>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className={`chip px-2 py-0.5 text-[11px] font-medium ${
                            chunk.source_tier === 'tier_1_verified'
                              ? 'text-[var(--state-pos)]'
                              : chunk.source_tier === 'tier_3_unverified'
                                ? 'text-[var(--state-neg)]'
                                : 'text-[var(--text-muted)]'
                          }`}
                        >
                          {formatSourceTier(chunk.source_tier)}
                        </span>
                        {chunk.security_flags.map((flag) => (
                          <span
                            key={flag}
                            className="chip px-2 py-0.5 text-[11px] font-medium text-[var(--state-neg)]"
                          >
                            {formatSecurityFlag(flag)}
                          </span>
                        ))}
                      </div>
                    </div>

                    <h4 className="mt-2 text-sm font-medium text-[var(--text-primary)]">
                      {chunk.title}
                    </h4>
                    <div className="mt-0.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--text-muted)]">
                      <span>
                        {chunk.source_name} · {formatDateDDMMYYYY(chunk.published_at)}
                      </span>
                      {externalUrl ? (
                        <a
                          href={externalUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 font-medium text-[var(--text-primary)] hover:underline"
                        >
                          <span>Open original source</span>
                          <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                        </a>
                      ) : (
                        <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 text-[10px] font-medium text-[var(--text-muted)]">
                          Live Test Event
                        </span>
                      )}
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
