import { useEffect, useMemo, useState } from 'react'
import type { StockOverview } from '../types/veritas'
import { cleanTicker, formatINR, formatMarketCapCr } from '../utils/displayFormatters'

interface AnalysisProgressCardProps {
  companyName: string
  overview: StockOverview | null
}

const STAGES: { minPct: number; label: string }[] = [
  { minPct: 0, label: '1. Gathering market prices & official filings' },
  { minPct: 22, label: '2. Building the case to buy' },
  { minPct: 45, label: '3. Checking risks & valuation' },
  { minPct: 68, label: '4. Fact-checking every source & filtering rumours' },
  { minPct: 86, label: '5. Writing your final verdict' },
]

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
        ? `, changing ${overview.day_change >= 0 ? '+' : ''}${formatINR(overview.day_change)} (${overview.day_change_pct >= 0 ? '+' : ''}${overview.day_change_pct.toFixed(2)}%) today`
        : ''
    facts.push(`Latest share price sits at ${formatINR(overview.last_price)}${moveText}.`)
  }

  if (overview.pe_ratio !== null) {
    facts.push(
      `At ${overview.pe_ratio.toFixed(1)}x P/E, investors currently pay ${formatINR(overview.pe_ratio, 1)} for every ₹1 of annual company profit.`,
    )
  }

  if (overview.company_description) {
    const sentences = overview.company_description
      .split(/(?<=[.!?])\s+/)
      .map((s) => s.trim())
      .filter((s) => s.length > 25 && s.length < 210)
    for (const sentence of sentences.slice(0, 2)) {
      facts.push(sentence)
    }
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

  const facts = useMemo(() => buildDynamicFacts(companyName, overview), [companyName, overview])

  useEffect(() => {
    const progressTimer = window.setInterval(() => {
      setProgress((prev) => {
        if (prev >= 94) return 94
        const step = prev < 30 ? 6 : prev < 65 ? 4 : 2
        return Math.min(94, prev + step)
      })
    }, 450)
    return () => window.clearInterval(progressTimer)
  }, [])

  useEffect(() => {
    setFactIdx(0)
    if (facts.length <= 1) return
    const factTimer = window.setInterval(() => {
      setFactIdx((prev) => (prev + 1) % facts.length)
    }, 3200)
    return () => window.clearInterval(factTimer)
  }, [facts])

  let activeStage = STAGES[0].label
  for (const s of STAGES) {
    if (progress >= s.minPct) activeStage = s.label
  }

  return (
    <section className="surface-card p-6" aria-live="polite" aria-label="Research progress">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-xs font-medium text-[var(--text-muted)]">
            Analyzing {companyName}
          </div>
          <h3 className="mt-1 text-base font-medium text-[var(--text-primary)]">{activeStage}</h3>
        </div>
        <span className="font-mono-num text-sm font-medium text-[var(--text-primary)]">
          {progress}%
        </span>
      </div>

      {/* Horizontal Gradual Progress Bar */}
      <div className="mt-3 h-2 w-full overflow-hidden rounded-[4px] bg-[var(--bg-subtle)] hairline">
        <div
          className="h-full bg-[var(--text-primary)] transition-[width] duration-500 ease-out"
          style={{ width: `${progress}%` }}
        />
      </div>

      {/* Stage Milestones Strip */}
      <div className="mt-3 grid grid-cols-5 gap-1.5 text-[11px] text-[var(--text-muted)]">
        {STAGES.map((stage, idx) => {
          const done = progress >= (STAGES[idx + 1]?.minPct ?? 95)
          const active = activeStage === stage.label
          return (
            <div
              key={stage.label}
              className={`truncate ${
                done || active ? 'font-medium text-[var(--text-primary)]' : 'opacity-65'
              }`}
            >
              {stage.label.replace(/^\d+\.\s*/, '')}
            </div>
          )
        })}
      </div>

      {/* While You Wait — Quick Company Facts */}
      <div className="mt-5 subtle-card p-4">
        <div className="text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
          While you wait — Quick Company Facts
        </div>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-primary)]">
          {facts[factIdx % facts.length]}
        </p>
      </div>
    </section>
  )
}
