import type {
  DemoPortfolioSnapshot,
  HealthStatus,
  PaperAllocation,
  QuotaErrorPayload,
  ResearchRunResult,
  ShockDiffResult,
  ShockInputPayload,
  ShockParseMode,
  ShockParseResult,
  SimulationResult,
  StockOverview,
  WatchlistInstrument,
} from '../types/veritas'

export class ApiQuotaError extends Error {
  readonly payload: QuotaErrorPayload

  constructor(payload: QuotaErrorPayload) {
    super(payload.message)
    this.name = 'ApiQuotaError'
    this.payload = payload
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  })

  if (!response.ok) {
    let message = `Request failed (${response.status})`
    let errBody: Record<string, unknown> | null = null
    try {
      const parsed = await response.json()
      if (parsed && typeof parsed === 'object') {
        errBody = parsed as Record<string, unknown>
      }
    } catch {
      // Proxy timeout / non-JSON error body handled below
    }

    const code = errBody?.error_code
    if (
      (response.status === 429 || response.status === 503) &&
      (code === 'RATE_LIMIT_MINUTE' ||
        code === 'QUOTA_EXHAUSTED_DAILY' ||
        code === 'AI_SERVICE_UNAVAILABLE' ||
        code === 'UPSTREAM_UNAVAILABLE')
    ) {
      throw new ApiQuotaError(errBody as unknown as QuotaErrorPayload)
    }

    const nestedErr = errBody?.error as Record<string, unknown> | undefined
    if (typeof nestedErr?.message === 'string') {
      message = nestedErr.message
    } else if (typeof errBody?.detail === 'string') {
      message = errBody.detail
    } else if (errBody?.detail) {
      message = JSON.stringify(errBody.detail)
    }

    const isMissingConfig = /not configured|missing/i.test(message)
    if (
      !isMissingConfig &&
      (response.status === 429 ||
        response.status === 503 ||
        (response.status === 502 &&
          /(503|service unavailable|overloaded|capacity|quota|free limit|rate limit)/i.test(
            message,
          )))
    ) {
      throw new ApiQuotaError({
        error_code: response.status === 429 ? 'RATE_LIMIT_MINUTE' : 'AI_SERVICE_UNAVAILABLE',
        message,
        retry_after_seconds: 30,
        repo_url: 'https://github.com/qonstellations/Veritas',
      })
    }

    throw new Error(message)
  }

  return (await response.json()) as T
}

export function getHealth(): Promise<HealthStatus> {
  return requestJson<HealthStatus>('/api/health')
}

export async function getDemoPortfolio(): Promise<DemoPortfolioSnapshot | null> {
  const response = await fetch('/api/demo/portfolio', {
    headers: { 'Content-Type': 'application/json' },
  })
  if (response.status === 404) {
    return null
  }
  if (!response.ok) {
    return null
  }
  return (await response.json()) as DemoPortfolioSnapshot
}

export function getWatchlist(): Promise<WatchlistInstrument[]> {
  return requestJson<WatchlistInstrument[]>('/api/watchlist')
}

export function searchInstruments(query: string): Promise<WatchlistInstrument[]> {
  const params = new URLSearchParams({ q: query })
  return requestJson<WatchlistInstrument[]>(`/api/instruments/search?${params.toString()}`)
}

export function getStockOverview(symbol: string, asOf?: string | null): Promise<StockOverview> {
  const clean = encodeURIComponent(symbol.trim())
  const query = asOf ? `?${new URLSearchParams({ as_of: asOf }).toString()}` : ''
  return requestJson<StockOverview>(`/api/stocks/${clean}/overview${query}`)
}

export function runResearch(payload: {
  ticker: string
  start_date?: string | null
  as_of?: string | null
  horizon_weeks?: number
}): Promise<ResearchRunResult> {
  return requestJson<ResearchRunResult>('/api/research/run', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function parseShockSource(payload: {
  mode: ShockParseMode
  url?: string
  filename?: string
  content_base64?: string
  text?: string
}): Promise<ShockParseResult> {
  return requestJson<ShockParseResult>('/api/shock/parse', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function runShock(payload: {
  baseline_run_id?: string | null
  ticker?: string | null
  as_of?: string | null
  shock: ShockInputPayload
}): Promise<ShockDiffResult> {
  return requestJson<ShockDiffResult>('/api/research/shock', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function rebalancePortfolio(payload: {
  tickers?: string[]
  as_of?: string | null
  horizon_weeks?: number
  paper_capital_inr?: number
  max_single_position_weight?: number
  max_sector_weight?: number
  max_drawdown_limit?: number
  min_conviction_for_trade?: number
}): Promise<PaperAllocation> {
  return requestJson<PaperAllocation>('/api/portfolio/rebalance', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function runSimulation(payload: {
  ticker: string
  start_date: string
  end_date: string
  step_days?: number
  initial_capital_inr?: number
}): Promise<SimulationResult> {
  return requestJson<SimulationResult>('/api/simulation/run', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
