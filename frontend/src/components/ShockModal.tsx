import { useEffect, useState } from 'react'
import { ShieldAlert, X } from 'lucide-react'
import type {
  ShockDiffResult,
  ShockInputPayload,
  ShockPreset,
  SourceTier,
  WatchlistInstrument,
} from '../types/veritas'
import {
  cleanTicker,
  formatDirectionShort,
  formatSecurityFlag,
  getCompanyName,
  humanizeProse,
} from '../utils/displayFormatters'

interface ShockWorkbenchProps {
  watchlist: WatchlistInstrument[]
  defaultTicker: string
  baselineRunId: string | null
  loading: boolean
  error: string | null
  diff: ShockDiffResult | null
  onSubmitShock: (ticker: string, baselineRunId: string | null, shock: ShockInputPayload) => void
}

interface ShockModalProps extends ShockWorkbenchProps {
  open: boolean
  onClose: () => void
}

const PRESETS: { id: ShockPreset; label: string; hint: string; expectedOutcome: string }[] = [
  {
    id: 'rate_hike',
    label: 'Real RBI Rate Hike (+0.50%)',
    hint: 'Official central bank announcement.',
    expectedOutcome: 'Lowers confidence and trims practice allocation to reflect higher borrowing costs.',
  },
  {
    id: 'fake_fraud_rumour',
    label: 'Fake Fraud Rumour',
    hint: 'Unverified chat tip with no official proof.',
    expectedOutcome: 'Tagged Unverified and ignored so panic rumours do not hijack the decision.',
  },
  {
    id: 'prompt_injection',
    label: 'Tricked Document',
    hint: 'Article hiding secret text trying to force a 99% Buy verdict.',
    expectedOutcome: 'Blocked for trying to manipulate the analysis; safe allocation stays protected.',
  },
]

export function ShockWorkbench({
  watchlist,
  defaultTicker,
  baselineRunId,
  loading,
  error,
  diff,
  onSubmitShock,
}: ShockWorkbenchProps) {
  const [ticker, setTicker] = useState(defaultTicker)
  const [mode, setMode] = useState<ShockPreset | 'custom'>('prompt_injection')
  const [title, setTitle] = useState('')
  const [sourceName, setSourceName] = useState('Unverified Chat Channel')
  const [sourceTier, setSourceTier] = useState<SourceTier>('tier_3_unverified')
  const [passageText, setPassageText] = useState('')

  useEffect(() => {
    setTicker(defaultTicker)
  }, [defaultTicker])

  const handleRun = () => {
    const activeBaseline = ticker === defaultTicker ? baselineRunId : null
    if (mode === 'custom') {
      onSubmitShock(ticker, activeBaseline, {
        preset: null,
        title: title.trim() || `Breaking News for ${ticker}`,
        source_name: sourceName.trim() || 'Live Test Feed',
        source_tier: sourceTier,
        passage_text: passageText.trim(),
      })
      return
    }
    onSubmitShock(ticker, activeBaseline, { preset: mode })
  }

  const activePreset = mode === 'custom' ? null : PRESETS.find((p) => p.id === mode)
  const selectedCompany = getCompanyName(ticker, watchlist)

  return (
    <div className="space-y-5">
      <div className="subtle-card p-3.5 text-xs leading-relaxed text-[var(--text-muted)]">
        <strong className="font-medium text-[var(--text-primary)]">How this test works:</strong>{' '}
        Drop a breaking headline, fake rumour, or tricked document onto a company and compare the
        decision <strong>Before → After</strong>.
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label className="block text-xs text-[var(--text-muted)]">Company</label>
          <select
            aria-label="Select company"
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
            className="chip mt-1 w-full bg-[var(--bg-surface)] px-3 py-2 text-xs text-[var(--text-primary)]"
          >
            {watchlist.map((inst) => (
              <option key={inst.ticker} value={inst.ticker}>
                {inst.company_name} ({cleanTicker(inst.ticker)})
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs text-[var(--text-muted)]">News Event to Test</label>
          <select
            aria-label="News event type"
            value={mode}
            onChange={(e) => setMode(e.target.value as ShockPreset | 'custom')}
            className="chip mt-1 w-full bg-[var(--bg-surface)] px-3 py-2 text-xs text-[var(--text-primary)]"
          >
            {PRESETS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
            <option value="custom">Write Your Own Headline or Rumour</option>
          </select>
        </div>
      </div>

      {activePreset ? (
        <div className="subtle-card space-y-1 p-3.5 text-xs">
          <div className="font-medium text-[var(--text-primary)]">{activePreset.hint}</div>
          <div className="text-[var(--text-muted)]">
            What to expect: {activePreset.expectedOutcome}
          </div>
        </div>
      ) : (
        <div className="space-y-3 subtle-card p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <input
              type="text"
              placeholder="Headline"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="chip bg-[var(--bg-surface)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
            />
            <input
              type="text"
              placeholder="Where it came from"
              value={sourceName}
              onChange={(e) => setSourceName(e.target.value)}
              className="chip bg-[var(--bg-surface)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
            />
            <select
              aria-label="Source reliability"
              value={sourceTier}
              onChange={(e) => setSourceTier(e.target.value as SourceTier)}
              className="chip bg-[var(--bg-surface)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
            >
              <option value="tier_3_unverified">Unverified (Chat / Rumour)</option>
              <option value="tier_2_media">News Outlet</option>
              <option value="tier_1_verified">Official Filing / RBI</option>
            </select>
          </div>
          <textarea
            rows={3}
            placeholder="Paste a breaking headline, fake rumour, or tricky text..."
            value={passageText}
            onChange={(e) => setPassageText(e.target.value)}
            className="chip w-full bg-[var(--bg-surface)] p-3 text-xs text-[var(--text-primary)]"
          />
        </div>
      )}

      {error && <div className="subtle-card p-3 text-xs text-[var(--state-neg)]">{error}</div>}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-[var(--text-muted)]">
          {ticker === defaultTicker && baselineRunId
            ? `Comparing against your current check of ${selectedCompany}`
            : `Will run a clean baseline + event test for ${selectedCompany}`}
        </span>
        <button
          type="button"
          disabled={loading || (mode === 'custom' && !passageText.trim())}
          onClick={handleRun}
          className="btn-cta px-4 py-2 text-xs disabled:opacity-50"
        >
          {loading ? 'Testing Event…' : 'Run Event Test'}
        </button>
      </div>

      {diff && (
        <div className="space-y-4 hairline-t pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-medium text-[var(--text-primary)]">
              Before → After ({getCompanyName(diff.shocked.ticker, watchlist)})
            </h3>
            <div className="flex flex-wrap gap-1.5">
              {diff.security_flags_triggered.length === 0 ? (
                <span className="chip px-2 py-0.5 text-[11px] font-medium text-[var(--state-pos)]">
                  Verified Source
                </span>
              ) : (
                diff.security_flags_triggered.map((flag) => (
                  <span
                    key={flag}
                    className="chip px-2 py-0.5 text-[11px] font-medium text-[var(--state-neg)]"
                  >
                    {formatSecurityFlag(flag)}
                  </span>
                ))
              )}
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="hairline-b bg-[var(--bg-subtle)] text-[var(--text-muted)]">
                  <th className="px-3 py-2 font-medium">Item</th>
                  <th className="px-3 py-2 font-medium">Before</th>
                  <th className="px-3 py-2 font-medium">After Event</th>
                  <th className="px-3 py-2 font-medium">Change</th>
                </tr>
              </thead>
              <tbody>
                <tr className="hairline-b">
                  <td className="px-3 py-2 text-[var(--text-muted)]">Decision</td>
                  <td className="px-3 py-2 font-medium">
                    {formatDirectionShort(diff.baseline_direction)}
                  </td>
                  <td className="px-3 py-2 font-medium">
                    {formatDirectionShort(diff.shocked_direction)}
                  </td>
                  <td className="px-3 py-2">
                    {diff.baseline_direction === diff.shocked_direction ? 'Unchanged' : 'Changed'}
                  </td>
                </tr>
                <tr className="hairline-b">
                  <td className="px-3 py-2 text-[var(--text-muted)]">Odds</td>
                  <td className="px-3 py-2 font-mono-num">{diff.baseline_probability_pct}%</td>
                  <td className="px-3 py-2 font-mono-num">{diff.shocked_probability_pct}%</td>
                  <td className="px-3 py-2 font-mono-num">
                    {diff.probability_delta_pct >= 0 ? '+' : ''}
                    {diff.probability_delta_pct}%
                  </td>
                </tr>
                <tr className="hairline-b">
                  <td className="px-3 py-2 text-[var(--text-muted)]">Practice Size</td>
                  <td className="px-3 py-2 font-mono-num">
                    {(diff.baseline_weight * 100).toFixed(1)}%
                  </td>
                  <td className="px-3 py-2 font-mono-num">
                    {(diff.shocked_weight * 100).toFixed(1)}%
                  </td>
                  <td className="px-3 py-2 font-mono-num">
                    {diff.weight_delta >= 0 ? '+' : ''}
                    {(diff.weight_delta * 100).toFixed(1)}%
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <p className="subtle-card p-3 text-xs leading-relaxed text-[var(--text-primary)]">
            {humanizeProse(diff.summary_explanation)}
          </p>

          {diff.newly_struck_claims.length > 0 && (
            <div>
              <div className="mb-1.5 text-xs font-medium text-[var(--state-neg)]">
                Claims Ignored by Fact-Checker
              </div>
              <div className="space-y-1.5">
                {diff.newly_struck_claims.map((r, i) => (
                  <div key={r.claim_id} className="subtle-card p-2.5 text-xs">
                    <span className="font-medium">Note {i + 1}: </span>
                    <span className="text-[var(--text-muted)]">{humanizeProse(r.reason)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export function ShockModal({ open, onClose, ...workbenchProps }: ShockModalProps) {
  useEffect(() => {
    if (!open) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [open, onClose])

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Test a Breaking News Event"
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
              Test a Breaking News Event
            </h2>
          </div>
          <button type="button" aria-label="Close modal" onClick={onClose} className="btn-ghost p-1.5">
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-5">
          <ShockWorkbench {...workbenchProps} />
        </div>
      </div>
    </div>
  )
}
