import type { QuantSnapshot, StockOverview, WatchlistInstrument } from '../types/veritas'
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
  quantSnapshot?: QuantSnapshot | null
  loading: boolean
  fallbackInstrument: WatchlistInstrument | null
  asOfDate: string
}

const CURATED_COMPANY_DESCRIPTIONS: Record<string, string> = {
  HDFCBANK:
    "India's largest private-sector bank, offering retail and wholesale banking, home loans, treasury operations, and digital payments.",
  ICICIBANK:
    'Leading private-sector bank providing retail and corporate banking, SME lending, treasury, and wealth management across India.',
  TCS: 'Global IT services, consulting, and enterprise technology company serving banking, retail, manufacturing, and telecom clients.',
  INFY: 'Global technology consulting and digital services provider helping enterprises modernize cloud, data, and AI platforms.',
  RELIANCE:
    'Operates across oil-to-chemicals (O2C), oil and gas exploration, organized retail (Reliance Retail), Jio telecom, and new energy.',
  LT: 'Indian engineering, procurement, and construction (EPC) conglomerate spanning infrastructure, power transmission, and heavy manufacturing.',
  BHARTIARTL:
    'Leading telecom provider operating mobile 4G/5G, home broadband, enterprise connectivity, and digital services in India and Africa.',
  ITC: 'Diversified Indian conglomerate spanning packaged FMCG foods, personal care, agribusiness, paperboards, and cigarettes.',
  HINDUNILVR:
    "India's largest fast-moving consumer goods company across home care, beauty and personal care, and packaged foods.",
  SUNPHARMA:
    "India's largest pharmaceutical company across specialty dermatology, chronic branded therapies, and global generic medicines.",
}

export function StockOverviewCard({
  overview,
  quantSnapshot = null,
  loading,
  fallbackInstrument,
  asOfDate,
}: StockOverviewCardProps) {
  const ticker = cleanTicker(
    overview?.ticker ?? quantSnapshot?.ticker ?? fallbackInstrument?.ticker ?? 'HDFCBANK',
  )
  const companyName = overview?.company_name ?? fallbackInstrument?.company_name ?? ticker
  const sector = overview?.sector ?? quantSnapshot?.sector ?? fallbackInstrument?.sector ?? 'NSE Equity'
  const dayChange = overview?.day_change ?? null
  const dayChangePct = overview?.day_change_pct ?? null
  const isPositiveDay = (dayChange ?? 0) >= 0

  const resolvedPrice = overview?.last_price ?? quantSnapshot?.price_metrics.last_close ?? null
  const resolvedPe = overview?.pe_ratio ?? quantSnapshot?.fundamentals.pe_ratio ?? null
  const resolvedMarketCapCr = overview?.market_cap_inr_cr ?? null
  const resolvedSource = overview?.source ?? quantSnapshot?.source ?? null
  const resolvedAsOf = overview?.as_of ?? quantSnapshot?.as_of ?? asOfDate

  const rawDescription = overview?.company_description?.trim()
  const isGenericFallback =
    !rawDescription || /trades on the National Stock Exchange \(NSE\)\.?$/i.test(rawDescription)
  const curatedDesc = CURATED_COMPANY_DESCRIPTIONS[ticker]
  const resolvedDescription = !isGenericFallback
    ? rawDescription
    : curatedDesc ??
      (loading
        ? `Loading company overview for ${companyName}...`
        : `${companyName} (${sector}) is listed on India's National Stock Exchange (NSE) and tracked across filings, market prices, and financial news.`)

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
              <span>{formatAsOfDate(resolvedAsOf)}</span>
              {resolvedSource && (
                <>
                  <span>·</span>
                  <span>{formatDataSource(resolvedSource)}</span>
                </>
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-baseline gap-6">
          <div className="text-right">
            <div className="text-[11px] text-[var(--text-muted)]">Share Price</div>
            <div className="mt-0.5 font-mono-num text-2xl font-medium text-[var(--text-primary)]">
              {loading && resolvedPrice === null ? 'Loading…' : formatINR(resolvedPrice)}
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

          {(loading || resolvedMarketCapCr !== null) && (
            <div className="text-right">
              <div className="text-[11px] text-[var(--text-muted)]">Market Value</div>
              <div className="mt-0.5 font-mono-num text-lg text-[var(--text-primary)]">
                {loading && resolvedMarketCapCr === null
                  ? 'Loading…'
                  : formatMarketCapCr(resolvedMarketCapCr)}
              </div>
            </div>
          )}

          {(loading || resolvedPe !== null) && (
            <div className="text-right">
              <div className="text-[11px] text-[var(--text-muted)]">P/E Ratio</div>
              <div className="mt-0.5 font-mono-num text-lg text-[var(--text-primary)]">
                {loading && resolvedPe === null
                  ? 'Loading…'
                  : resolvedPe !== null
                    ? `${resolvedPe.toFixed(1)}x`
                    : 'Not reported'}
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="mt-4">
        <div className="text-xs font-medium text-[var(--text-muted)]">About the company</div>
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-primary)]">
          {resolvedDescription}
        </p>
      </div>
    </section>
  )
}
