import { useEffect, useState } from 'react'
import { getCompanyInitials } from '../utils/displayFormatters'

interface CompanyAvatarProps {
  name: string
  ticker: string
  logoUrl?: string | null
  size?: 'sm' | 'lg'
}

export function CompanyAvatar({
  name,
  ticker,
  logoUrl,
  size = 'sm',
}: CompanyAvatarProps) {
  const [imgFailed, setImgFailed] = useState(false)

  useEffect(() => {
    setImgFailed(false)
  }, [logoUrl, ticker])

  const dims = size === 'lg' ? 'h-11 w-11 text-sm' : 'h-8 w-8 text-xs'
  const initials = getCompanyInitials(name || ticker)

  if (logoUrl && !imgFailed) {
    return (
      <div
        className={`${dims} shrink-0 overflow-hidden rounded-[8px] bg-[var(--bg-surface)] hairline flex items-center justify-center p-1`}
      >
        <img
          src={logoUrl}
          alt={`${name} logo`}
          className="h-full w-full object-contain"
          loading="lazy"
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
