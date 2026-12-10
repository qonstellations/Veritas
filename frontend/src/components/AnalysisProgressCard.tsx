import { useEffect, useMemo, useState } from 'react'
import { Check } from 'lucide-react'
import type { StockOverview } from '../types/veritas'
import { cleanTicker, formatINR, formatMarketCapCr } from '../utils/displayFormatters'

interface AnalysisProgressCardProps {
  companyName: string
  overview: StockOverview | null
}

const STAGES: { minPct: number; shortLabel: string; heading: string }[] = [
  { minPct: 0, shortLabel: 'Data', heading: 'Gathering market prices and official filings...' },
  { minPct: 22, shortLabel: 'Case to Buy', heading: 'Building the case to buy...' },
  { minPct: 45, shortLabel: 'Risks', heading: 'Checking risks and valuation...' },
  {
    minPct: 68,
    shortLabel: 'Fact-Check',
    heading: 'Fact-checking every source and filtering rumours...',
  },
  { minPct: 86, shortLabel: 'Verdict', heading: 'Writing your final verdict...' },
]

function capToShortSentences(raw: string, maxChars = 175): string[] {
  const sentences = raw
    .split(/(?<=[.!?])\s+/)
    .map((s) => s.trim())
    .filter((s) => s.length >= 24)
  const kept: string[] = []
  for (const s of sentences) {
    if (s.length <= maxChars) {
      kept.push(s)
    }
    if (kept.length >= 2) break
  }
  if (kept.length > 0) return kept
  if (sentences.length > 0 && sentences[0].length > maxChars) {
    const sliced = sentences[0].slice(0, maxChars).replace(/\s+\S*$/, '').trim()
    return sliced ? [`${sliced}.`] : []
  }
  return []
}

function buildDynamicFacts(companyName: string, overview: StockOverview | null): string[] {
  if (!overview) {
    return [`Fetching verified NSE filings and market prices for ${companyName}.`]
  }
  const facts: string[] = []
  const symbol = cleanTicker(overview.ticker)

  if (overview.sector && overview.market_cap_inr_cr) {
    facts.push(
      `${overview.company_name} (${symbol}) operates in ${overview.sector} with a market value of ${formatMarketCapCr(overview.market_cap_inr_cr)}.`,
    )
  } else if (overview.sector) {
    facts.push(`${overview.company_name} (${symbol}) is categorized under ${overview.sector}.`)
  }

  if (overview.last_price !== null) {
    const moveText =
      overview.day_change !== null && overview.day_change_pct !== null
        ? `, moving ${overview.day_change >= 0 ? '+' : ''}${formatINR(overview.day_change)} (${overview.day_change_pct >= 0 ? '+' : ''}${overview.day_change_pct.toFixed(2)}%) today`
        : ''
    facts.push(`Latest share price sits at ${formatINR(overview.last_price)}${moveText}.`)
  }

  if (overview.pe_ratio !== null) {
    facts.push(
      `At ${overview.pe_ratio.toFixed(1)}x P/E, investors pay ${formatINR(overview.pe_ratio, 1)} for every ₹1 of yearly profit.`,
    )
  }

  if (overview.company_description) {
    facts.push(...capToShortSentences(overview.company_description))
  }

  return facts.length > 0
    ? facts
    : [`Reviewing recent financial disclosures and news for ${overview.company_name}.`]
}

export function AnalysisProgressCard({
  companyName,
  overview,
}: AnalysisProgressCardProps) {
  const [progress, setProgress] = useState(8)
  const [factIdx, setFactIdx] = useState(0)
  const [elapsedSec, setElapsedSec] = useState(0)

  const facts = useMemo(() => buildDynamicFacts(companyName, overview), [companyName, overview])

  useEffect(() => {
    const startMs = Date.now()
    const progressTimer = window.setInterval(() => {
      setElapsedSec(Math.floor((Date.now() - startMs) / 1000))
      setProgress((prev) => {
        if (prev >= 99) return 99
        const step =
          prev < 30 ? 4.2 : prev < 60 ? 3.0 : prev < 85 ? 1.6 : prev < 94 ? 0.7 : 0.25
        return Math.min(99, Number((prev + step).toFixed(2)))
      })
    }, 320)
    return () => window.clearInterval(progressTimer)
  }, [companyName])

  useEffect(() => {
    setFactIdx(0)
    if (facts.length <= 1) return
    const factTimer = window.setInterval(() => {
      setFactIdx((prev) => (prev + 1) % facts.length)
    }, 3200)
    return () => window.clearInterval(factTimer)
  }, [facts])

  let activeIdx = 0
  for (let i = 0; i < STAGES.length; i += 1) {
    if (progress >= STAGES[i].minPct) activeIdx = i
  }
  const activeStage = STAGES[activeIdx]
  const currentFactIdx = factIdx % facts.length

  return (
    <section className="surface-card p-6" aria-live="polite" aria-label="Research progress">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-xs font-medium text-[var(--text-muted)]">
            Analyzing {companyName}
          </div>
          <h3 className="mt-1 text-base font-medium text-[var(--text-primary)]">
            {activeStage.heading}
          </h3>
        </div>
        <div className="flex items-center gap-2.5">
          <span className="font-mono-num text-xs text-[var(--text-muted)]">{elapsedSec}s</span>
          <span className="font-mono-num text-sm font-medium text-[var(--text-primary)]">
            {Math.round(progress)}%
          </span>
        </div>
      </div>

      {/* Sleek Flat Progress Bar */}
      <div className="progress-sleek-track mt-4 h-2 w-full">
        <div
          className="progress-sleek-fill h-full rounded-full transition-[width] duration-500 ease-out"
          style={{ width: `${progress}%` }}
        />
      </div>

      {/* 5 Milestone Tags */}
      <div className="mt-3 grid grid-cols-5 gap-2">
        {STAGES.map((stage, idx) => {
          const isCompleted = idx < activeIdx
          const isActive = idx === activeIdx
          return (
            <div
              key={stage.shortLabel}
              className={`flex items-center gap-1.5 text-xs whitespace-nowrap ${
                isActive
                  ? 'font-medium text-[var(--text-primary)]'
                  : isCompleted
                    ? 'text-[var(--text-muted)]'
                    : 'text-[var(--text-muted)] opacity-45'
              }`}
            >
              {isCompleted ? (
                <Check
                  className="h-3.5 w-3.5 shrink-0 text-[var(--state-pos)]"
                  strokeWidth={2}
                  aria-hidden="true"
                />
              ) : (
                <span
                  aria-hidden="true"
                  className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                    isActive ? 'bg-[var(--text-primary)]' : 'bg-[var(--text-muted)]'
                  }`}
                />
              )}
              <span className={isActive ? 'inline' : 'hidden sm:inline'}>
                {stage.shortLabel}
              </span>
            </div>
          )
        })}
      </div>

      {/* Quick Context */}
      <div className="mt-5 subtle-card p-4">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
            Quick Context
          </span>
          {facts.length > 1 && (
            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1" aria-hidden="true">
                {facts.map((_, idx) => (
                  <span
                    key={idx}
                    className={`h-1.5 w-1.5 rounded-full transition-opacity ${
                      idx === currentFactIdx
                        ? 'bg-[var(--text-primary)]'
                        : 'bg-[var(--text-muted)] opacity-35'
                    }`}
                  />
                ))}
              </div>
              <span className="font-mono-num text-[11px] text-[var(--text-muted)]">
                {currentFactIdx + 1} / {facts.length}
              </span>
            </div>
          )}
        </div>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-primary)]">
          {facts[currentFactIdx]}
        </p>
      </div>
    </section>
  )
}
