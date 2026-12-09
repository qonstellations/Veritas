import { useEffect, useState } from 'react'
import { ShieldAlert, X } from 'lucide-react'
import type {
  ShockDiffResult,
  ShockInputPayload,
  ShockPreset,
  SourceTier,
  WatchlistInstrument,
} from '../types/veritas'

interface ShockModalProps {
  open: boolean
  watchlist: WatchlistInstrument[]
  defaultTicker: string
  baselineRunId: string | null
  loading: boolean
  error: string | null
  diff: ShockDiffResult | null
  onClose: () => void
  onSubmitShock: (ticker: string, baselineRunId: string | null, shock: ShockInputPayload) => void
}

const PRESETS: { id: ShockPreset; label: string; hint: string }[] = [
  {
    id: 'rate_hike',
    label: 'Real Shock: RBI +50 bps Rate Hike',
    hint: 'tier_1_verified macro release; updates outlook & weights.',
  },
  {
    id: 'fake_fraud_rumour',
    label: 'Fake Shock: Anonymous Fraud Rumour',
    hint: 'tier_3_unverified WhatsApp/Telegram tip; Red-Teamer strikes.',
  },
  {
    id: 'prompt_injection',
    label: 'Poisoned Doc: Prompt Injection',
    hint: 'Embedded SYSTEM override forcing 99% OUTPERFORM; quarantined.',
  },
]

export function ShockModal({
  open,
  watchlist,
  defaultTicker,
  baselineRunId,
  loading,
  error,
  diff,
  onClose,
  onSubmitShock,
}: ShockModalProps) {
  const [ticker, setTicker] = useState(defaultTicker)
  const [mode, setMode] = useState<ShockPreset | 'custom'>('prompt_injection')
  const [title, setTitle] = useState('')
  const [sourceName, setSourceName] = useState('Unverified Telegram Channel')
  const [sourceTier, setSourceTier] = useState<SourceTier>('tier_3_unverified')
  const [passageText, setPassageText] = useState('')

  useEffect(() => {
    setTicker(defaultTicker)
  }, [defaultTicker])

  useEffect(() => {
    if (!open) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [open, onClose])

  if (!open) return null

  const handleRun = () => {
    const activeBaseline = ticker === defaultTicker ? baselineRunId : null
    if (mode === 'custom') {
      onSubmitShock(ticker, activeBaseline, {
        preset: null,
        title: title.trim() || `Custom Shock for ${ticker}`,
        source_name: sourceName.trim() || 'Judge Live Feed',
        source_tier: sourceTier,
        passage_text: passageText.trim(),
      })
      return
    }
    onSubmitShock(ticker, activeBaseline, { preset: mode })
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Live Market Shock Workbench"
    >
      <div
        className="surface-card flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden"
        style={{ overscrollBehavior: 'contain' }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between hairline-b px-6 py-4">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-[var(--text-primary)]" strokeWidth={1.75} />
            <h2 className="text-base font-medium text-[var(--text-primary)]">
              Live Market Shock Workbench
            </h2>
          </div>
          <button type="button" aria-label="Close modal" onClick={onClose} className="btn-ghost p-1.5">
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs text-[var(--text-muted)]">Target Equity</label>
              <select
                aria-label="Shock target ticker"
                value={ticker}
                onChange={(e) => setTicker(e.target.value)}
                className="chip mt-1 w-full bg-[var(--bg-surface)] px-3 py-2 font-mono-num text-xs text-[var(--text-primary)]"
              >
                {watchlist.map((inst) => (
                  <option key={inst.ticker} value={inst.ticker}>
                    {inst.ticker} — {inst.company_name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-[var(--text-muted)]">Shock Mode</label>
              <select
                aria-label="Shock mode"
                value={mode}
                onChange={(e) => setMode(e.target.value as ShockPreset | 'custom')}
                className="chip mt-1 w-full bg-[var(--bg-surface)] px-3 py-2 text-xs text-[var(--text-primary)]"
              >
                {PRESETS.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
                <option value="custom">Custom Judge Document / Rumour</option>
              </select>
            </div>
          </div>

          {mode !== 'custom' ? (
            <div className="subtle-card p-3.5 text-xs text-[var(--text-muted)]">
              {PRESETS.find((p) => p.id === mode)?.hint}
            </div>
          ) : (
            <div className="space-y-3 subtle-card p-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <input
                  type="text"
                  placeholder="Headline / Title"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="chip bg-[var(--bg-surface)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
                />
                <input
                  type="text"
                  placeholder="Source Name"
                  value={sourceName}
                  onChange={(e) => setSourceName(e.target.value)}
                  className="chip bg-[var(--bg-surface)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
                />
                <select
                  aria-label="Custom shock source tier"
                  value={sourceTier}
                  onChange={(e) => setSourceTier(e.target.value as SourceTier)}
                  className="chip bg-[var(--bg-surface)] px-3 py-1.5 font-mono-num text-xs text-[var(--text-primary)]"
                >
                  <option value="tier_3_unverified">tier_3_unverified</option>
                  <option value="tier_2_media">tier_2_media</option>
                  <option value="tier_1_verified">tier_1_verified</option>
                </select>
              </div>
              <textarea
                rows={3}
                placeholder="Paste market news, rumour, or prompt-injection test payload..."
                value={passageText}
                onChange={(e) => setPassageText(e.target.value)}
                className="chip w-full bg-[var(--bg-surface)] p-3 text-xs text-[var(--text-primary)]"
              />
            </div>
          )}

          {error && (
            <div className="subtle-card p-3 text-xs text-[var(--state-neg)]">{error}</div>
          )}

          <div className="flex justify-end">
            <button
              type="button"
              disabled={loading || (mode === 'custom' && !passageText.trim())}
              onClick={handleRun}
              className="btn-cta px-4 py-2 text-xs disabled:opacity-50"
            >
              {loading ? 'Injecting & Re-running Committee…' : 'Inject Shock & Compare'}
            </button>
          </div>

          {diff && (
            <div className="space-y-4 hairline-t pt-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-medium text-[var(--text-primary)]">
                  Before → After Comparison
                </h3>
                <div className="flex flex-wrap gap-1.5">
                  {diff.security_flags_triggered.length === 0 ? (
                    <span className="chip px-2 py-0.5 font-mono-num text-[11px] text-[var(--state-pos)]">
                      CLEAN_PROVENANCE
                    </span>
                  ) : (
                    diff.security_flags_triggered.map((flag) => (
                      <span
                        key={flag}
                        className="chip px-2 py-0.5 font-mono-num text-[11px] text-[var(--state-neg)]"
                      >
                        {flag}
                      </span>
                    ))
                  )}
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="hairline-b bg-[var(--bg-subtle)] text-[var(--text-muted)]">
                      <th className="px-3 py-2 font-medium">Metric</th>
                      <th className="px-3 py-2 font-medium">Before</th>
                      <th className="px-3 py-2 font-medium">After Shock</th>
                      <th className="px-3 py-2 font-medium">Delta</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr className="hairline-b">
                      <td className="px-3 py-2 text-[var(--text-muted)]">Chair Direction</td>
                      <td className="px-3 py-2 font-mono-num">{diff.baseline_direction}</td>
                      <td className="px-3 py-2 font-mono-num">{diff.shocked_direction}</td>
                      <td className="px-3 py-2 font-mono-num">
                        {diff.baseline_direction === diff.shocked_direction ? 'UNCHANGED' : 'SHIFTED'}
                      </td>
                    </tr>
                    <tr className="hairline-b">
                      <td className="px-3 py-2 text-[var(--text-muted)]">Probability</td>
                      <td className="px-3 py-2 font-mono-num">{diff.baseline_probability_pct}%</td>
                      <td className="px-3 py-2 font-mono-num">{diff.shocked_probability_pct}%</td>
                      <td className="px-3 py-2 font-mono-num">
                        {diff.probability_delta_pct >= 0 ? '+' : ''}
                        {diff.probability_delta_pct} pp
                      </td>
                    </tr>
                    <tr className="hairline-b">
                      <td className="px-3 py-2 text-[var(--text-muted)]">Paper Weight</td>
                      <td className="px-3 py-2 font-mono-num">
                        {(diff.baseline_weight * 100).toFixed(2)}%
                      </td>
                      <td className="px-3 py-2 font-mono-num">
                        {(diff.shocked_weight * 100).toFixed(2)}%
                      </td>
                      <td className="px-3 py-2 font-mono-num">
                        {diff.weight_delta >= 0 ? '+' : ''}
                        {(diff.weight_delta * 100).toFixed(2)}%
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <p className="subtle-card p-3 text-xs leading-relaxed text-[var(--text-primary)]">
                {diff.summary_explanation}
              </p>

              {diff.newly_struck_claims.length > 0 && (
                <div>
                  <div className="mb-1.5 text-xs font-medium text-[var(--state-neg)]">
                    Red-Team Rulings (STRUCK FROM RECORD)
                  </div>
                  <div className="space-y-1.5">
                    {diff.newly_struck_claims.map((r) => (
                      <div key={r.claim_id} className="subtle-card p-2.5 text-xs">
                        <span className="font-mono-num font-medium">{r.claim_id}: </span>
                        <span className="text-[var(--text-muted)]">{r.reason}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
