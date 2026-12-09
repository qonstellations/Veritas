import type { StockOverview, WatchlistInstrument } from '../types/veritas'
import {
  cleanTicker,
  formatAsOfDate,
  formatDataSource,
  formatINR,
  formatMarketCapCr,
} from '../utils/displayFormatters'
import { CompanyAvatar } from './CompanyAvatar'

interface StockOverviewCardProps {
  overview: StockOverview | null
  loading: boolean
  fallbackInstrument: WatchlistInstrument | null
  asOfDate: string
}

export function StockOverviewCard({
  overview,
  loading,
  fallbackInstrument,
  asOfDate,
}: StockOverviewCardProps) {
  const ticker = cleanTicker(overview?.ticker ?? fallbackInstrument?.ticker ?? 'HDFCBANK')
  const companyName = overview?.company_name ?? fallbackInstrument?.company_name ?? ticker
  const sector = overview?.sector ?? fallbackInstrument?.sector ?? 'Indian Equity'
  const dayChange = overview?.day_change ?? null
  const dayChangePct = overview?.day_change_pct ?? null
  const isPositiveDay = (dayChange ?? 0) >= 0

  return (
    <section className="surface-card p-6" aria-label={`${companyName} stock overview`}>
      <div className="flex flex-wrap items-start justify-between gap-4 hairline-b pb-5">
        <div className="flex items-start gap-3.5">
          <CompanyAvatar
            name={companyName}
            ticker={ticker}
            logoUrl={overview?.logo_url}
            size="lg"
          />
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xl font-medium tracking-[-0.015em] text-[var(--text-primary)]">
                {companyName}
              </h2>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 font-mono-num text-xs text-[var(--text-primary)]">
                {ticker}
              </span>
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 text-xs text-[var(--text-muted)]">
                {sector}
              </span>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-[var(--text-muted)]">
              <span>{formatAsOfDate(overview?.as_of ?? asOfDate)}</span>
              {overview && (
                <>
                  <span>·</span>
                  <span>{formatDataSource(overview.source)}</span>
                </>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-baseline gap-6">
          <div className="text-right">
            <div className="text-[11px] text-[var(--text-muted)]">Share Price</div>
            <div className="mt-0.5 font-mono-num text-2xl font-medium text-[var(--text-primary)]">
              {loading && !overview ? 'Loading…' : formatINR(overview?.last_price)}
            </div>
            {dayChange !== null && (
              <div
                className={`font-mono-num text-xs ${
                  isPositiveDay ? 'text-[var(--state-pos)]' : 'text-[var(--state-neg)]'
                }`}
              >
                {dayChange >= 0 ? '+' : ''}
                {formatINR(dayChange)}
                {dayChangePct !== null
                  ? ` (${dayChangePct >= 0 ? '+' : ''}${dayChangePct.toFixed(2)}%)`
                  : ''}
              </div>
            )}
          </div>

          <div className="text-right">
            <div className="text-[11px] text-[var(--text-muted)]">Market Value</div>
            <div className="mt-0.5 font-mono-num text-lg text-[var(--text-primary)]">
              {formatMarketCapCr(overview?.market_cap_inr_cr)}
            </div>
          </div>

          <div className="text-right">
            <div className="text-[11px] text-[var(--text-muted)]">P/E Ratio</div>
            <div className="mt-0.5 font-mono-num text-lg text-[var(--text-primary)]">
              {overview?.pe_ratio !== null && overview?.pe_ratio !== undefined
                ? `${overview.pe_ratio.toFixed(1)}x`
                : '—'}
            </div>
          </div>
        </div>
      </div>

      <div className="mt-4">
        <div className="text-xs font-medium text-[var(--text-muted)]">About the company</div>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-primary)]">
          {overview?.company_description ??
            (loading
              ? `Loading profile details for ${companyName}...`
              : `${companyName} trades on the National Stock Exchange (NSE).`)}
        </p>
      </div>
    </section>
  )
}
