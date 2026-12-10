export type ThemeMode = 'light' | 'dark'
export type SourceTier = 'tier_1_verified' | 'tier_2_media' | 'tier_3_unverified'
export type SecurityFlag = 'prompt_injection_suspected' | 'unverified_rumour'
export type ForecastDirection = 'OUTPERFORM' | 'UNDERPERFORM' | 'NEUTRAL' | 'NO_TRADE'
export type ClaimStatus = 'SURVIVED' | 'STRUCK_FROM_RECORD'
export type PositionAction = 'ALLOCATE' | 'NO_TRADE'
export type ShockPreset = 'rate_hike' | 'fake_fraud_rumour' | 'prompt_injection'

export interface HealthStatus {
  status: string
  upstox_configured: boolean
  llm_configured: boolean
  groq_configured: boolean
  llm_api_mode: string
  llm_base_url_configured: boolean
  llm_analyst_model: string | null
  llm_chair_model: string | null
  llm_missing_fields: string[]
  live_network_enabled: boolean
  watchlist_count: number
  cached_runs: number
  demo_snapshot_available?: boolean
  repo_url?: string
}

export interface WatchlistInstrument {
  ticker: string
  company_name: string
  instrument_key: string
  isin: string
  sector: string
  yfinance_symbol: string
}

export interface StockOverview {
  ticker: string
  company_name: string
  instrument_key: string
  sector: string
  last_price: number | null
  previous_close: number | null
  day_change: number | null
  day_change_pct: number | null
  market_cap_inr_cr: number | null
  market_cap_formatted: string | null
  pe_ratio: number | null
  company_description: string | null
  logo_url: string | null
  source: 'upstox' | 'yfinance' | 'cache'
  as_of: string
}

export interface PriceMetrics {
  last_close: number
  return_1m_pct: number | null
  return_3m_pct: number | null
  vs_nifty50_3m_pct: number | null
  annualized_volatility_30d: number | null
  volume_ratio_20d: number | null
}

export interface Fundamentals {
  pe_ratio: number | null
  revenue_growth_yoy_pct: number | null
  net_margin_pct: number | null
  debt_to_equity: number | null
  period_ended: string | null
}

export interface QuantSnapshot {
  ticker: string
  instrument_key: string
  sector: string
  as_of: string
  source: 'upstox' | 'yfinance' | 'cache'
  price_metrics: PriceMetrics
  fundamentals: Fundamentals
}

export interface EvidenceChunk {
  chunk_id: string
  doc_id: string
  ticker: string
  doc_type: string
  title: string
  source_name: string
  source_tier: SourceTier
  url: string | null
  published_at: string
  ingested_via: string
  passage_text: string
  security_flags: SecurityFlag[]
}

export interface AgentClaim {
  claim_id: string
  agent_role: 'catalyst' | 'forensic'
  statement: string
  cited_chunk_ids: string[]
  quant_refs: string[]
}

export interface CatalystBrief {
  summary: string
  upside_thin: boolean
  claims: AgentClaim[]
}

export interface ForensicBrief {
  summary: string
  claims: AgentClaim[]
}

export interface RedTeamRuling {
  claim_id: string
  agent_role: 'catalyst' | 'forensic'
  status: ClaimStatus
  reason: string
  flagged_chunk_ids: string[]
}

export interface RedTeamAudit {
  summary: string
  rulings: RedTeamRuling[]
  rejected_claim_ids: string[]
  security_warnings: string[]
}

export interface RetailTermGlossaryItem {
  term: string
  plain_english: string
}

export interface ChairThesis {
  plain_english_summary: string
  direction: ForecastDirection
  probability_pct: number
  horizon_weeks: number
  forecast_statement: string
  surviving_claim_ids: string[]
  cited_chunk_ids: string[]
  invalidation_triggers: string[]
  glossary: RetailTermGlossaryItem[]
  disclosures: string[]
}

export interface CitationVerificationReport {
  passed: boolean
  total_citations_checked: number
  valid_citations: number
  invalid_chunk_ids: string[]
  struck_leaks: string[]
  injection_leaks: string[]
  citation_accuracy_pct: number
}

export interface RunTelemetry {
  model_analyst: string
  model_chair: string
  prompt_tokens: number
  completion_tokens: number
  estimated_cost_usd: number
  latency_ms: number
}

export interface PaperPosition {
  ticker: string
  sector: string
  action: PositionAction
  weight: number
  allocation_inr: number
  rationale: string
}

export interface StressScenarioResult {
  scenario_name: string
  description: string
  portfolio_impact_pct: number
  portfolio_impact_inr: number
  breaches_drawdown_limit: boolean
}

export interface PaperAllocation {
  capital_inr: number
  positions: PaperPosition[]
  cash_weight: number
  cash_inr: number
  no_trade_reasons: string[]
  max_single_position_cap: number
  max_sector_cap: number
  max_drawdown_limit: number
  stress_tests: StressScenarioResult[]
}

export interface ResearchRunResult {
  run_id: string
  ticker: string
  as_of: string
  start_date?: string | null
  total_sources_fetched?: number | null
  quant_snapshot: QuantSnapshot
  evidence_chunks: EvidenceChunk[]
  catalyst: CatalystBrief
  forensic: ForensicBrief
  red_team: RedTeamAudit
  chair: ChairThesis
  citation_report: CitationVerificationReport
  portfolio_allocation: PaperAllocation
  telemetry: RunTelemetry
  sim_cache_hit?: boolean
}

export interface ShockDiffResult {
  baseline_run_id: string
  shock_run_id: string
  injected_chunk: EvidenceChunk
  baseline_direction: ForecastDirection
  shocked_direction: ForecastDirection
  baseline_probability_pct: number
  shocked_probability_pct: number
  probability_delta_pct: number
  baseline_weight: number
  shocked_weight: number
  weight_delta: number
  newly_struck_claims: RedTeamRuling[]
  security_flags_triggered: SecurityFlag[]
  summary_explanation: string
  impact_explanation: string
  added_points: string[]
  blocked_points: string[]
  cache_hit?: boolean
  baseline: ResearchRunResult
  shocked: ResearchRunResult
}

export interface SimulationPoint {
  as_of: string
  portfolio_nav: number
  nifty50_nav: number
  active_weight: number
  action: PositionAction
  probability_pct: number
  direction: ForecastDirection
  source: string
}

export interface SimulationResult {
  ticker: string
  start_date: string
  end_date: string
  initial_capital_inr: number
  final_portfolio_nav: number
  portfolio_return_pct: number
  nifty50_return_pct: number
  excess_return_pct: number
  max_drawdown_pct: number
  points: SimulationPoint[]
}

export interface ShockInputPayload {
  preset?: ShockPreset | null
  title?: string | null
  source_name?: string | null
  source_tier?: SourceTier
  url?: string | null
  passage_text?: string | null
}

export type ShockParseMode = 'url' | 'document' | 'text'

export interface ShockParseResult {
  headline: string
  source_name: string
  source_tier: SourceTier
  url: string | null
  passage_text: string
  detected_format: string
  warnings: string[]
}

export interface PortfolioCustomization {
  paper_capital_inr: number
  max_single_position_weight: number
  max_sector_weight: number
  max_drawdown_limit: number
  min_conviction_for_trade: number
}

export interface QuotaErrorPayload {
  error_code:
    | 'RATE_LIMIT_MINUTE'
    | 'QUOTA_EXHAUSTED_DAILY'
    | 'AI_SERVICE_UNAVAILABLE'
    | 'UPSTREAM_UNAVAILABLE'
  message: string
  retry_after_seconds: number
  repo_url: string
}

export interface DemoPortfolioSnapshot {
  generated_at: string
  as_of: string
  start_date: string
  horizon_weeks: number
  runs: ResearchRunResult[]
  allocation: PaperAllocation
  simulation: SimulationResult | null
}
