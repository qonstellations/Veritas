import { useEffect, useRef, useState } from 'react'
import { Search } from 'lucide-react'
import { searchInstruments } from '../api/client'
import type { WatchlistInstrument } from '../types/veritas'
import { cleanTicker } from '../utils/displayFormatters'
import { CompanyAvatar } from './CompanyAvatar'

interface StockSearchBarProps {
  watchlist: WatchlistInstrument[]
  selectedTicker: string
  onSelectInstrument: (inst: WatchlistInstrument) => void
}

const DOMAIN_HINTS: Record<string, string> = {
  HDFCBANK: 'hdfcbank.com',
  ICICIBANK: 'icicibank.com',
  TCS: 'tcs.com',
  INFY: 'infosys.com',
  RELIANCE: 'ril.com',
  LT: 'larsentoubro.com',
  BHARTIARTL: 'airtel.in',
  ITC: 'itcportal.com',
  HINDUNILVR: 'hul.co.in',
  SUNPHARMA: 'sunpharma.com',
}

function logoHintUrl(ticker: string): string | null {
  const domain = DOMAIN_HINTS[cleanTicker(ticker).toUpperCase()]
  return domain ? `https://www.google.com/s2/favicons?domain=${domain}&sz=128` : null
}

export function StockSearchBar({
  watchlist,
  selectedTicker,
  onSelectInstrument,
}: StockSearchBarProps) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [remoteHits, setRemoteHits] = useState<WatchlistInstrument[]>([])
  const [searching, setSearching] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === '/' && !e.metaKey && !e.ctrlKey && !e.altKey) {
        const tag = (document.activeElement?.tagName ?? '').toUpperCase()
        if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') {
          e.preventDefault()
          inputRef.current?.focus()
          setOpen(true)
        }
      } else if (e.key === 'Escape') {
        setOpen(false)
        inputRef.current?.blur()
      }
    }
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    document.addEventListener('mousedown', onDocClick)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('mousedown', onDocClick)
    }
  }, [])

  useEffect(() => {
    const trimmed = query.trim()
    if (trimmed.length < 2) {
      setRemoteHits([])
      setSearching(false)
      return
    }
    setSearching(true)
    const timer = window.setTimeout(() => {
      searchInstruments(trimmed)
        .then(setRemoteHits)
        .catch(() => setRemoteHits([]))
        .finally(() => setSearching(false))
    }, 180)
    return () => window.clearTimeout(timer)
  }, [query])

  const needle = query.trim().toLowerCase()
  const localMatches = needle
    ? watchlist.filter(
        (inst) =>
          inst.ticker.toLowerCase().includes(needle) ||
          inst.company_name.toLowerCase().includes(needle) ||
          inst.sector.toLowerCase().includes(needle),
      )
    : watchlist

  const seen = new Set(localMatches.map((m) => cleanTicker(m.ticker)))
  const merged = [...localMatches]
  for (const h of remoteHits) {
    const sym = cleanTicker(h.ticker)
    if (!seen.has(sym)) {
      seen.add(sym)
      merged.push(h)
    }
  }

  const pick = (inst: WatchlistInstrument) => {
    onSelectInstrument(inst)
    setQuery('')
    setOpen(false)
    inputRef.current?.blur()
  }

  return (
    <div ref={wrapRef} className="relative w-full">
      <div className="flex items-center gap-2 rounded-[10px] bg-[var(--bg-surface)] px-3.5 py-2.5 hairline focus-within:outline focus-within:outline-1 focus-within:outline-[var(--text-primary)]">
        <Search className="h-4 w-4 shrink-0 text-[var(--text-muted)]" strokeWidth={1.75} />
        <input
          ref={inputRef}
          type="text"
          role="combobox"
          aria-expanded={open}
          aria-label="Search any NSE stock"
          placeholder="Search any NSE stock — Reliance, TCS, HDFC Bank..."
          value={query}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value)
            setOpen(true)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && merged.length > 0) {
              e.preventDefault()
              pick(merged[0])
            }
          }}
          className="w-full bg-transparent text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
        />
        <kbd
          aria-hidden="true"
          className="chip hidden bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono-num text-[11px] text-[var(--text-muted)] sm:inline-block"
        >
          /
        </kbd>
      </div>

      {open && (
        <div className="surface-card absolute top-full right-0 left-0 z-40 mt-2 max-h-80 overflow-y-auto p-1.5">
          {searching && (
            <div className="px-3 py-2 text-xs text-[var(--text-muted)]">Searching NSE…</div>
          )}
          {merged.length === 0 && !searching ? (
            <div className="px-3 py-3 text-xs text-[var(--text-muted)]">
              No matching NSE stocks found.
            </div>
          ) : (
            merged.slice(0, 12).map((inst) => {
              const isSelected = cleanTicker(inst.ticker) === cleanTicker(selectedTicker)
              return (
                <button
                  key={inst.instrument_key || inst.ticker}
                  type="button"
                  onClick={() => pick(inst)}
                  className={`flex w-full items-center justify-between gap-3 rounded-[8px] px-3 py-2 text-left transition-colors ${
                    isSelected
                      ? 'bg-[var(--bg-subtle)]'
                      : 'hover:bg-[var(--bg-subtle)]'
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <CompanyAvatar
                      name={inst.company_name}
                      ticker={cleanTicker(inst.ticker)}
                      logoUrl={logoHintUrl(inst.ticker)}
                      size="sm"
                    />
                    <div className="min-w-0">
                      <div className="truncate text-sm font-medium text-[var(--text-primary)]">
                        {inst.company_name}
                      </div>
                      <div className="font-mono-num text-xs text-[var(--text-muted)]">
                        {cleanTicker(inst.ticker)}
                      </div>
                    </div>
                  </div>
                  <span className="chip shrink-0 bg-[var(--bg-surface)] px-2 py-0.5 text-[11px] text-[var(--text-muted)]">
                    {inst.sector}
                  </span>
                </button>
              )
            })
          )}
        </div>
      )}
    </div>
  )
}
