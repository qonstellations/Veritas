import { useState } from 'react'
import { Check, Clock, Copy, ExternalLink, RefreshCw, Terminal } from 'lucide-react'
import type { QuotaErrorPayload } from '../types/veritas'

interface QuotaNoticeCardProps {
  payload: QuotaErrorPayload
  onRetry?: () => void
  onBrowseDemo?: () => void
}

const QUICKSTART_LINES = [
  'git clone https://github.com/qonstellations/Veritas.git && cd Veritas',
  'cp .env.example .env   # add your own LLM_BASE_URL, LLM_API_KEY & models',
  'uv sync && uv run uvicorn veritas.api.app:app --port 8080',
].join('\n')

export function QuotaNoticeCard({
  payload,
  onRetry,
  onBrowseDemo,
}: QuotaNoticeCardProps) {
  const [copied, setCopied] = useState(false)
  const isMinuteLimit = payload.error_code === 'RATE_LIMIT_MINUTE'
  const repoUrl = payload.repo_url || 'https://github.com/qonstellations/Veritas'

  const copyQuickstart = () => {
    if (navigator.clipboard) {
      navigator.clipboard.writeText(QUICKSTART_LINES).then(() => {
        setCopied(true)
        window.setTimeout(() => setCopied(false), 2000)
      })
    }
  }

  if (isMinuteLimit) {
    return (
      <section className="surface-card p-5" role="status" aria-live="polite">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <Clock className="mt-0.5 h-4 w-4 shrink-0 text-[var(--text-muted)]" strokeWidth={1.75} />
            <div>
              <h3 className="text-sm font-medium text-[var(--text-primary)]">
                Shared demo is busy right now — try again in ~{payload.retry_after_seconds}s.
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-[var(--text-muted)]">
                Live stock checks queue on a shared free-tier rate limit so everyone gets a clean run.
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {onBrowseDemo && (
              <button
                type="button"
                onClick={onBrowseDemo}
                className="btn-ghost px-3 py-1.5 text-xs"
              >
                Browse Pre-loaded Portfolio
              </button>
            )}
            {onRetry && (
              <button
                type="button"
                onClick={onRetry}
                className="btn-cta inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs"
              >
                <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
                <span>Try Again</span>
              </button>
            )}
          </div>
        </div>
      </section>
    )
  }

  return (
    <section className="surface-card space-y-4 p-5" role="status" aria-live="polite">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-2xl space-y-1.5">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-[var(--text-primary)]" strokeWidth={1.75} />
            <h3 className="text-sm font-medium text-[var(--text-primary)]">
              Today&apos;s shared demo quota has been reached.
            </h3>
          </div>
          <p className="text-xs leading-relaxed text-[var(--text-muted)]">
            You can still explore every company verdict, argument, and cited source in the
            pre-loaded demo portfolio.
          </p>
          <p className="text-xs leading-relaxed text-[var(--text-muted)]">
            For unlimited live checks, self-host VERITAS on your own machine with your own API
            key—we intentionally don&apos;t ask for API keys in the browser so your credentials
            never touch our server.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {onBrowseDemo && (
            <button
              type="button"
              onClick={onBrowseDemo}
              className="btn-ghost px-3 py-1.5 text-xs"
            >
              Browse Pre-loaded Portfolio
            </button>
          )}
          <a
            href={repoUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="btn-cta inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs"
          >
            <span>Self-Host on GitHub</span>
            <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} />
          </a>
        </div>
      </div>

      {/* Compact Copyable 3-Line Quickstart */}
      <div className="subtle-card overflow-hidden">
        <div className="flex items-center justify-between hairline-b px-3.5 py-2">
          <span className="text-[11px] font-medium text-[var(--text-muted)]">
            3-Step Local Quickstart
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
          {QUICKSTART_LINES}
        </pre>
      </div>
    </section>
  )
}
