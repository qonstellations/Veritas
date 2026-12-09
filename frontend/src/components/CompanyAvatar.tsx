import { useEffect, useState } from 'react'
import { cleanTicker, getCompanyInitials } from '../utils/displayFormatters'

interface CompanyAvatarProps {
  name: string
  ticker: string
  logoUrl?: string | null
  size?: 'sm' | 'lg'
}

function defaultHighResLogo(ticker: string): string | null {
  const sym = cleanTicker(ticker).toUpperCase()
  return sym && /^[A-Z0-9]+$/.test(sym)
    ? `https://assets-netstorage.groww.in/stock-assets/logos2/${sym}.png`
    : null
}

export function CompanyAvatar({
  name,
  ticker,
  logoUrl,
  size = 'sm',
}: CompanyAvatarProps) {
  const resolvedUrl = logoUrl || defaultHighResLogo(ticker)
  const [imgFailed, setImgFailed] = useState(false)

  useEffect(() => {
    setImgFailed(false)
  }, [resolvedUrl, ticker])

  const dims = size === 'lg' ? 'h-12 w-12 text-sm' : 'h-8 w-8 text-xs'
  const initials = getCompanyInitials(name || ticker)

  if (resolvedUrl && !imgFailed) {
    return (
      <div
        className={`${dims} shrink-0 overflow-hidden rounded-[8px] bg-[var(--bg-surface)] hairline flex items-center justify-center p-1`}
      >
        <img
          src={resolvedUrl}
          alt={`${name} logo`}
          className="h-full w-full object-contain"
          loading="lazy"
          onLoad={(e) => {
            if (e.currentTarget.naturalWidth > 0 && e.currentTarget.naturalWidth < 32) {
              setImgFailed(true)
            }
          }}
          onError={() => setImgFailed(true)}
        />
      </div>
    )
  }

  return (
    <div
      aria-hidden="true"
      className={`${dims} shrink-0 rounded-[8px] bg-[var(--bg-subtle)] hairline flex items-center justify-center font-mono-num font-medium text-[var(--text-primary)]`}
    >
      {initials}
    </div>
  )
}
