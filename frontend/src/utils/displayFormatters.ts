import type {
  ClaimStatus,
  EvidenceChunk,
  ForecastDirection,
  PositionAction,
  SecurityFlag,
  SourceTier,
  WatchlistInstrument,
} from '../types/veritas'

const MONTHS_SHORT = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
]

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

export function formatHumanDate(raw: string | null | undefined, includeYear = true): string {
  if (!raw) return '—'
  const datePart = raw.slice(0, 10)
  const parts = datePart.split('-')
  if (parts.length !== 3) return raw
  const year = Number(parts[0])
  const monthIdx = Number(parts[1]) - 1
  const day = Number(parts[2])
  if (!Number.isFinite(year) || monthIdx < 0 || monthIdx > 11 || !Number.isFinite(day)) {
    return raw
  }
  const base = `${MONTHS_SHORT[monthIdx]} ${day}`
  return includeYear ? `${base}, ${year}` : base
}

export function formatAsOfDate(raw: string | null | undefined): string {
  if (!raw) return '—'
  return `As of ${formatHumanDate(raw, true)}`
}

export function formatDateWindow(start: string, end: string): string {
  return `${formatHumanDate(start, false)} – ${formatHumanDate(end, false)} Simulation`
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
      return 'Trim'
    case 'NEUTRAL':
      return 'Wait'
    case 'NO_TRADE':
      return 'Skip'
  }
}

export function formatDirectionHeadline(direction: ForecastDirection): string {
  switch (direction) {
    case 'OUTPERFORM':
      return 'Buy — Likely to Beat Nifty 50'
    case 'UNDERPERFORM':
      return 'Trim — Likely to Lag Nifty 50'
    case 'NEUTRAL':
      return 'Wait — Keep Watching for Now'
    case 'NO_TRADE':
      return 'Skip — Stay Safely in Cash'
  }
}

export function formatPositionAction(action: PositionAction): string {
  return action === 'ALLOCATE' ? 'Buy' : 'Skip'
}

export function formatClaimStatus(status: ClaimStatus): string {
  return status === 'STRUCK_FROM_RECORD' ? 'Ignored' : 'Verified'
}

export function formatDataSource(source: 'upstox' | 'yfinance' | 'cache'): string {
  switch (source) {
    case 'upstox':
      return 'Live NSE Prices'
    case 'yfinance':
      return 'Public Market Prices'
    case 'cache':
      return 'Saved Price Snapshot'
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
  const shortDate = formatHumanDate(chunk.published_at, false)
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
  return text
    .replace(/\bSTRUCK_FROM_RECORD\b|\bSTRUCK FROM RECORD\b/g, 'Ignored')
    .replace(/\bNO_TRADE\b/g, 'Skip')
    .replace(/\bOUTPERFORM\b/g, 'Buy')
    .replace(/\bUNDERPERFORM\b/g, 'Trim')
    .replace(/\bNEUTRAL\b/g, 'Wait')
    .replace(/\bALLOCATE\b/g, 'Buy')
    .replace(/\btier_1_verified\b/g, 'Official Filing')
    .replace(/\btier_2_media\b/g, 'News')
    .replace(/\btier_3_unverified\b/g, 'Unverified')
    .replace(/\bprompt_injection_suspected\b/g, 'manipulation attempt')
    .replace(/\bunverified_rumour\b/g, 'unverified rumour')
}
