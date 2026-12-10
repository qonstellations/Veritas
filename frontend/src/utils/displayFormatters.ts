import type {
  ClaimStatus,
  EvidenceChunk,
  ForecastDirection,
  PositionAction,
  SecurityFlag,
  SourceTier,
  WatchlistInstrument,
} from '../types/veritas'

export function cleanTicker(raw: string): string {
  return raw.replace(/^NSE_EQ\|/i, '').replace(/\.NS$/i, '').trim()
}

export function getCompanyName(
  ticker: string,
  watchlist: WatchlistInstrument[],
): string {
  const symbol = cleanTicker(ticker)
  const hit = watchlist.find((w) => cleanTicker(w.ticker) === symbol)
  return hit?.company_name ?? symbol
}

export function getCompanyInitials(nameOrTicker: string): string {
  const cleaned = nameOrTicker.replace(/\b(Ltd\.?|Limited|Industries|India)\b/gi, '').trim()
  const words = cleaned.split(/\s+/).filter(Boolean)
  if (words.length >= 2) {
    return `${words[0][0]}${words[1][0]}`.toUpperCase()
  }
  return cleaned.slice(0, 2).toUpperCase() || 'NS'
}

export function toIsoDate(dt: Date): string {
  const y = dt.getFullYear()
  const m = String(dt.getMonth() + 1).padStart(2, '0')
  const d = String(dt.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

export function todayIsoDate(): string {
  return toIsoDate(new Date())
}

export function daysAgoIsoDate(days: number, fromIso?: string): string {
  const base = fromIso ? parseIsoDate(fromIso) ?? new Date() : new Date()
  const copy = new Date(base.getFullYear(), base.getMonth(), base.getDate())
  copy.setDate(copy.getDate() - days)
  return toIsoDate(copy)
}

export function parseIsoDate(raw: string | null | undefined): Date | null {
  if (!raw) return null
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(raw.trim())
  if (!m) return null
  const year = Number(m[1])
  const month = Number(m[2]) - 1
  const day = Number(m[3])
  const dt = new Date(year, month, day)
  if (dt.getFullYear() !== year || dt.getMonth() !== month || dt.getDate() !== day) {
    return null
  }
  return dt
}

export function parseDDMMYYYYToIso(raw: string): string | null {
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(raw.trim())
  if (!m) return null
  const day = Number(m[1])
  const month = Number(m[2]) - 1
  const year = Number(m[3])
  const dt = new Date(year, month, day)
  if (dt.getFullYear() !== year || dt.getMonth() !== month || dt.getDate() !== day) {
    return null
  }
  return toIsoDate(dt)
}

/** Strict DD/MM/YYYY date formatting everywhere in UI. */
export function formatDateDDMMYYYY(raw: string | null | undefined): string {
  if (!raw) return '—'
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(raw.trim())
  if (!m) return raw
  return `${m[3]}/${m[2]}/${m[1]}`
}

export function formatAsOfDate(raw: string | null | undefined): string {
  if (!raw) return '—'
  return `As of ${formatDateDDMMYYYY(raw)}`
}

export function formatDateRangeDDMMYYYY(startIso: string, endIso: string): string {
  return `${formatDateDDMMYYYY(startIso)} – ${formatDateDDMMYYYY(endIso)}`
}

export function formatINR(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  const absFormatted = Math.abs(value).toLocaleString('en-IN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
  return value < 0 ? `-₹${absFormatted}` : `₹${absFormatted}`
}

export function formatINRWhole(value: number | null | undefined): string {
  return formatINR(value, 0)
}

export function formatMarketCapCr(valueCr: number | null | undefined): string {
  if (valueCr === null || valueCr === undefined || !Number.isFinite(valueCr)) return '—'
  return `₹${valueCr.toLocaleString('en-IN', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  })} Cr`
}

export function formatSourceTier(tier: SourceTier): string {
  switch (tier) {
    case 'tier_1_verified':
      return 'Official Filing'
    case 'tier_2_media':
      return 'News'
    case 'tier_3_unverified':
      return 'Unverified'
  }
}

export function formatSecurityFlag(flag: SecurityFlag): string {
  switch (flag) {
    case 'prompt_injection_suspected':
      return 'Blocked: Tried to manipulate the analysis'
    case 'unverified_rumour':
      return 'Blocked: Unverified rumour'
  }
}

export function formatDirectionShort(direction: ForecastDirection): string {
  switch (direction) {
    case 'OUTPERFORM':
      return 'Buy'
    case 'UNDERPERFORM':
      return 'Skip'
    case 'NEUTRAL':
      return 'Wait'
    case 'NO_TRADE':
      return 'Skip'
  }
}

export function formatDirectionHero(direction: ForecastDirection): string {
  switch (direction) {
    case 'OUTPERFORM':
      return 'Buy'
    case 'UNDERPERFORM':
      return 'Skip'
    case 'NEUTRAL':
      return 'Wait — Keep Watching'
    case 'NO_TRADE':
      return 'Skip'
  }
}

export function formatForecastSubtitle(
  direction: ForecastDirection,
  probabilityPct: number,
  horizonWeeks: number,
): string {
  if (direction === 'NO_TRADE' || probabilityPct < 45) {
    return `${probabilityPct}% odds to beat the Nifty 50 — not strong enough to invest practice money over ${horizonWeeks} weeks`
  }
  if (direction === 'NEUTRAL' || probabilityPct < 55) {
    return `${probabilityPct}% chance to match or edge past the Nifty 50 over the next ${horizonWeeks} weeks`
  }
  return `${probabilityPct}% chance to beat the Nifty 50 over the next ${horizonWeeks} weeks`
}

export function formatPositionAction(action: PositionAction): string {
  return action === 'ALLOCATE' ? 'Buy' : 'Skip'
}

export function formatClaimStatus(status: ClaimStatus): string {
  return status === 'STRUCK_FROM_RECORD' ? 'Ignored' : 'Verified'
}

export function formatDataSource(
  source: 'upstox' | 'yfinance' | 'cache',
  isSimCached = false,
): string {
  if (isSimCached) {
    return 'Data: cache (sim)'
  }
  switch (source) {
    case 'upstox':
      return 'Live NSE Prices'
    case 'yfinance':
      return 'Public Market Prices'
    case 'cache':
      return 'Saved Market Snapshot'
  }
}

export function formatVolatilityLabel(vol: number | null | undefined): string {
  if (vol === null || vol === undefined) return '—'
  const pct = vol <= 1.5 ? vol * 100 : vol
  const bucket = pct < 18 ? 'Steady' : pct <= 28 ? 'Moderate' : 'High'
  return `${bucket} (${Math.round(pct)}%)`
}

export function formatVsNifty(pct: number | null | undefined): string {
  if (pct === null || pct === undefined) return '—'
  if (Math.abs(pct) < 0.05) return 'In line with Nifty 50 (3M)'
  const abs = Math.abs(pct).toFixed(1)
  return pct > 0
    ? `${abs}% ahead of Nifty 50 (3M)`
    : `${abs}% behind Nifty 50 (3M)`
}

export function formatChunkOrigin(chunk: EvidenceChunk): string {
  const shortDate = formatDateDDMMYYYY(chunk.published_at)
  const docType = chunk.doc_type.toLowerCase()
  if (docType.includes('filing') || docType.includes('quarter')) {
    return `Quarterly Filing · ${shortDate}`
  }
  if (docType.includes('corp_action') || docType.includes('corporate')) {
    return `Company Notice · ${shortDate}`
  }
  if (docType.includes('shock')) {
    return `Live Test Event · ${shortDate}`
  }
  if (chunk.source_tier === 'tier_1_verified') {
    return `Official Release · ${shortDate}`
  }
  if (chunk.source_tier === 'tier_3_unverified') {
    return `Unverified Tip · ${shortDate}`
  }
  return `News Report · ${shortDate}`
}

export function buildCitationIndexMap(chunks: EvidenceChunk[]): Map<string, number> {
  const map = new Map<string, number>()
  chunks.forEach((chunk, index) => {
    map.set(chunk.chunk_id, index + 1)
  })
  return map
}

export function formatCitationNumber(
  chunkId: string,
  citationMap: Map<string, number>,
): string {
  const num = citationMap.get(chunkId)
  return num ? `[${num}]` : '[Source]'
}

export function formatClaimLabel(claimId: string, index: number): string {
  if (claimId.startsWith('cat')) return `Point ${index + 1}`
  if (claimId.startsWith('for')) return `Risk ${index + 1}`
  return `Note ${index + 1}`
}

export function getSafeExternalUrl(chunk: EvidenceChunk): string | null {
  if (!chunk.url) return null
  const trimmed = chunk.url.trim()
  if (/^https?:\/\//i.test(trimmed)) return trimmed
  return null
}

function normalizeRupeeAmountsInText(input: string): string {
  return input.replace(
    /\b(?:Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]+)?)|₹\s*([0-9]+(?:\.[0-9]+)?)/gi,
    (_match, p1, p2) => {
      const rawNumStr = String(p1 ?? p2 ?? '').replace(/,/g, '')
      const num = Number(rawNumStr)
      if (!Number.isFinite(num)) return _match
      const hasDecimals = rawNumStr.includes('.')
      return formatINR(num, hasDecimals ? 2 : 0)
    },
  )
}

export function humanizeProse(
  raw: string,
  citationMap?: Map<string, number>,
): string {
  let text = raw
  if (citationMap) {
    citationMap.forEach((num, cid) => {
      text = text.split(`[${cid}]`).join(`[${num}]`).split(cid).join(`[${num}]`)
    })
  }

  text = text
    // Clean duplicated phrasing like "Official Filing filing chunk [2]" -> "Official Filing [2]"
    .replace(/\bOfficial\s+Filing\s+(?:filing\s+)?chunks?\s*/gi, 'Official Filing ')
    .replace(/\b(filing|evidence|source)\s+chunks?\b/gi, 'source')
    .replace(/\bchunks?\b/gi, 'source')
    // Replace internal schema/quant tokens
    .replace(/\bdeterministic[_\s]+quant[_\s]+snapshot\b/gi, 'market data')
    .replace(/\bquant[_\s]+snapshot\b/gi, 'market data')
    .replace(/\breturn_1m_pct\b/gi, '1-month return')
    .replace(/\breturn_3m_pct\b/gi, '3-month return')
    .replace(/\bvs_nifty50_3m_pct\b/gi, '3-month return vs. Nifty 50')
    .replace(/\bannualized_volatility_30d\b/gi, '30-day price volatility')
    .replace(/\bvolume_ratio_20d\b/gi, '20-day volume ratio')
    .replace(/\bpe_ratio\b/gi, 'P/E ratio')
    .replace(/\brevenue_growth_yoy_pct\b/gi, 'YoY sales growth')
    .replace(/\bnet_margin_pct\b/gi, 'net profit margin')
    .replace(/\bdebt_to_equity\b/gi, 'debt-to-equity ratio')
    .replace(/\bperiod_ended\b/gi, 'reporting period')
    .replace(/\bSTRUCK_FROM_RECORD\b|\bSTRUCK FROM RECORD\b/g, 'Ignored')
    .replace(/\bNO_TRADE\b/g, 'Skip')
    .replace(/\bOUTPERFORM\b/g, 'Buy')
    .replace(/\bUNDERPERFORM\b/g, 'Skip')
    .replace(/\bNEUTRAL\b/g, 'Wait')
    .replace(/\bALLOCATE\b/g, 'Buy')
    .replace(/\btier_1_verified\b/gi, 'Official Filing')
    .replace(/\btier_2_media\b/gi, 'News')
    .replace(/\btier_3_unverified\b/gi, 'Unverified')
    .replace(/\bprompt_injection_suspected\b/gi, 'manipulation attempt')
    .replace(/\bunverified_rumour\b/gi, 'unverified rumour')

  return normalizeRupeeAmountsInText(text)
}

export function formatPortfolioRationale(
  rawRationale: string,
  action: PositionAction,
  weight: number,
  maxSingleCapPct = 20,
): string {
  const cleaned = rawRationale.trim()
  if (action === 'ALLOCATE') {
    const convMatch = /(\d+)%\s*conviction/i.exec(cleaned)
    const capMatch = /(\d+)%\s*single-stock/i.exec(cleaned)
    const convStr = convMatch ? `${convMatch[1]}% ` : ''
    const capPct = capMatch ? capMatch[1] : String(Math.round(maxSingleCapPct))
    const weightPct = (weight * 100).toFixed(1)
    const hasDrawdownDamper = /drawdown\s+damper/i.test(cleaned)
    const ddSuffix = hasDrawdownDamper ? ' (halved due to recent market drop)' : ''
    return `Strong ${convStr}odds; sized to ${weightPct}% based on price swings and your ${capPct}% safety cap${ddSuffix}.`
  }

  const lowConvMatch = /Conviction\s+(\d+)%\s+is below minimum trade threshold\s*\((\d+)%\)/i.exec(
    cleaned,
  )
  if (lowConvMatch) {
    return `Odds (${lowConvMatch[1]}%) are below your ${lowConvMatch[2]}% minimum — skipped for safety.`
  }

  if (/circuit breaker|drawdown/i.test(cleaned)) {
    return 'Paused for safety — losses reached your drop safety limit.'
  }

  if (/tier_1_verified|unverified|rumour|security flag/i.test(cleaned)) {
    return 'Skipped for safety — needs verified filings or trusted news before risking practice money.'
  }

  if (/citation|struck/i.test(cleaned)) {
    return 'Skipped for safety — supporting claims did not pass the source fact-check.'
  }

  if (/Chair direction is\s+NEUTRAL/i.test(cleaned)) {
    return 'Wait verdict — odds are too close to Nifty 50 to buy right now.'
  }

  if (/Chair direction is\s+(?:UNDERPERFORM|NO_TRADE)/i.test(cleaned)) {
    return 'Skipped for safety — odds favor staying in cash over the next 4 weeks.'
  }

  if (!cleaned) {
    return 'Skipped for safety — kept in cash.'
  }

  return humanizeProse(cleaned)
}
