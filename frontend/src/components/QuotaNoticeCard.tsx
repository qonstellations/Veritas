import { useState } from 'react'
import { Check, Clock, Copy, ExternalLink, RefreshCw, Sparkles, Terminal, X } from 'lucide-react'
import type { QuotaErrorPayload } from '../types/veritas'

interface QuotaNoticeCardProps {
  payload: QuotaErrorPayload
  onRetry?: () => void
  onBrowseDemo?: () => void
  onDismiss?: () => void
}

const ENV_SNIPPET_LINES = [
  'LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/',
  'LLM_MODEL=gemini-2.5-flash',
  'LLM_API_KEY=your-own-key-kept-local',
].join('\n')

export function QuotaNoticeCard({
  payload,
  onRetry,
  onBrowseDemo,
  onDismiss,
}: QuotaNoticeCardProps) {
  const [copied, setCopied] = useState(false)
  const isMinuteLimit = payload.error_code === 'RATE_LIMIT_MINUTE'
  const isServiceUnavailable =
    payload.error_code === 'AI_SERVICE_UNAVAILABLE' ||
    payload.error_code === 'UPSTREAM_UNAVAILABLE'
  const repoUrl = payload.repo_url || 'https://github.com/qonstellations/Veritas'

  const copyQuickstart = () => {
    if (navigator.clipboard) {
      navigator.clipboard.writeText(ENV_SNIPPET_LINES).then(() => {
        setCopied(true)
        window.setTimeout(() => setCopied(false), 2000)
      })
    }
  }

  const headline = isMinuteLimit
    ? `Shared demo AI is busy right now — try again in ~${payload.retry_after_seconds}s`
    : isServiceUnavailable
      ? 'Free-tier AI limit reached on this demo'
      : "Today's shared demo quota has been reached"

  return (
    <section
      className="surface-card space-y-4 p-5 sm:p-6"
      role="status"
      aria-live="polite"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl space-y-1.5">
          <div className="flex items-center gap-2">
            {isMinuteLimit ? (
              <Clock className="h-4 w-4 shrink-0 text-[var(--text-primary)]" strokeWidth={1.75} />
            ) : (
              <Terminal
                className="h-4 w-4 shrink-0 text-[var(--text-primary)]"
                strokeWidth={1.75}
              />
            )}
            <h3 className="text-base font-medium text-[var(--text-primary)]">{headline}</h3>
          </div>
          <p className="text-sm leading-relaxed text-[var(--text-muted)]">
            This live website runs on a shared free-tier AI quota, which has currently been
            exceeded or hit a provider limit. You can browse the pre-loaded sample portfolio right
            away, retry in a moment, or run VERITAS locally with your own API endpoint and model for
            unlimited checks.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="btn-cta inline-flex items-center gap-1.5 px-3.5 py-2 text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
              <span>Try Again</span>
            </button>
          )}
          {onBrowseDemo && (
            <button
              type="button"
              onClick={onBrowseDemo}
              className="btn-ink px-3.5 py-2 text-xs"
            >
              View Pre-Loaded Portfolio
            </button>
          )}
          <a
            href={repoUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="btn-ghost inline-flex items-center gap-1.5 px-3.5 py-2 text-xs"
          >
            <span>Self-Host on GitHub</span>
            <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} />
          </a>
          {onDismiss && (
            <button
              type="button"
              onClick={onDismiss}
              aria-label="Close notice"
              className="btn-ghost p-1.5 text-[var(--text-muted)]"
            >
              <X className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
          )}
        </div>
      </div>

      {/* Required vs Optional Keys Breakdown */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <div className="subtle-card p-3.5">
          <div className="text-xs font-medium text-[var(--text-primary)]">
            1. Required: Only your LLM API access
          </div>
          <p className="mt-1 text-xs leading-relaxed text-[var(--text-muted)]">
            Plug in any OpenAI-compatible endpoint, model name, and key (Gemini, Groq, OpenRouter,
            or Ollama). Keys never enter the browser and stay strictly in your local{' '}
            <span className="font-mono-num">.env</span>.
          </p>
        </div>

        <div className="subtle-card p-3.5">
          <div className="flex items-center gap-1.5 text-xs font-medium text-[var(--text-primary)]">
            <Sparkles className="h-3.5 w-3.5 text-[var(--state-pos)]" strokeWidth={1.75} />
            <span>2. Optional Bonus: Personal Upstox Token</span>
          </div>
          <ul className="mt-1 space-y-0.5 text-xs leading-relaxed text-[var(--text-muted)]">
            <li>• Live NSE quotes, daily candles, and market status directly from Upstox</li>
            <li>• Search all NSE stocks beyond the default 10-company watchlist</li>
            <li>• Company profiles, P/E ratios, corporate actions, and 7-day Upstox news</li>
          </ul>
        </div>
      </div>

      {/* Compact Copyable 3-Line .env Snippet */}
      <div className="subtle-card overflow-hidden">
        <div className="flex items-center justify-between hairline-b px-3.5 py-2">
          <span className="text-[11px] font-medium text-[var(--text-muted)]">
            Local .env Quickstart (we never ask for API keys in the browser)
          </span>
          <button
            type="button"
            onClick={copyQuickstart}
            className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--text-primary)] hover:opacity-80"
          >
            {copied ? (
              <>
                <Check className="h-3 w-3 text-[var(--state-pos)]" />
                <span>Copied</span>
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" />
                <span>Copy</span>
              </>
            )}
          </button>
        </div>
        <pre className="overflow-x-auto px-3.5 py-3 font-mono-num text-[11px] leading-relaxed text-[var(--text-primary)]">
          {ENV_SNIPPET_LINES}
        </pre>
      </div>
    </section>
  )
}
