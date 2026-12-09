import { useEffect, useRef, useState } from 'react'
import { ExternalLink, FileText, X } from 'lucide-react'
import type { EvidenceChunk } from '../types/veritas'
import {
  formatCitationNumber,
  formatDateDDMMYYYY,
  formatSourceTier,
  getSafeExternalUrl,
} from '../utils/displayFormatters'

interface SourceCitationChipsProps {
  chunkIds: string[]
  chunksById: Map<string, EvidenceChunk>
  citationMap: Map<string, number>
  onInspectInDrawer: (chunkId: string) => void
}

export function SourceCitationChips({
  chunkIds,
  chunksById,
  citationMap,
  onInspectInDrawer,
}: SourceCitationChipsProps) {
  const [openChunkId, setOpenChunkId] = useState<string | null>(null)
  const wrapRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!openChunkId) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenChunkId(null)
    }
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpenChunkId(null)
      }
    }
    window.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onDocClick)
    return () => {
      window.removeEventListener('keydown', onKey)
      document.removeEventListener('mousedown', onDocClick)
    }
  }, [openChunkId])

  if (chunkIds.length === 0) return null

  const activeChunk = openChunkId ? chunksById.get(openChunkId) ?? null : null
  const activeUrl = activeChunk ? getSafeExternalUrl(activeChunk) : null

  return (
    <div ref={wrapRef} className="relative flex flex-wrap items-center gap-1.5">
      {chunkIds.map((cid) => {
        const isActive = openChunkId === cid
        return (
          <button
            key={cid}
            type="button"
            onClick={() => setOpenChunkId((prev) => (prev === cid ? null : cid))}
            className={`chip px-2 py-0.5 font-mono-num text-[11px] transition-colors ${
              isActive
                ? 'bg-[var(--ink-btn-bg)] text-[var(--ink-btn-text)]'
                : 'bg-[var(--bg-subtle)] text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]'
            }`}
          >
            {formatCitationNumber(cid, citationMap)}
          </button>
        )
      })}

      {activeChunk && (
        <div
          role="dialog"
          aria-label="Source preview"
          className="surface-card absolute bottom-full left-0 z-40 mb-2 w-80 p-3.5 text-left"
        >
          <div className="flex items-start justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="chip bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono-num text-[10px] text-[var(--text-primary)]">
                {formatCitationNumber(activeChunk.chunk_id, citationMap)}
              </span>
              <span className="chip px-1.5 py-0.5 text-[10px] font-medium text-[var(--text-muted)]">
                {formatSourceTier(activeChunk.source_tier)}
              </span>
              <span className="font-mono-num text-[10px] text-[var(--text-muted)]">
                {formatDateDDMMYYYY(activeChunk.published_at)}
              </span>
            </div>
            <button
              type="button"
              aria-label="Close source preview"
              onClick={() => setOpenChunkId(null)}
              className="btn-ghost p-0.5"
            >
              <X className="h-3 w-3" />
            </button>
          </div>

          <div className="mt-2 text-xs font-medium leading-snug text-[var(--text-primary)]">
            {activeChunk.title}
          </div>
          <div className="mt-0.5 text-[11px] text-[var(--text-muted)]">
            {activeChunk.source_name}
          </div>
          <p className="mt-2 line-clamp-3 text-xs leading-relaxed text-[var(--text-muted)]">
            {activeChunk.passage_text}
          </p>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 hairline-t pt-2.5">
            {activeUrl ? (
              <a
                href={activeUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--text-primary)] hover:underline"
              >
                <span>Open original source</span>
                <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
              </a>
            ) : (
              <span className="chip bg-[var(--bg-subtle)] px-2 py-0.5 text-[10px] font-medium text-[var(--text-muted)]">
                Live Test Event
              </span>
            )}

            <button
              type="button"
              onClick={() => {
                setOpenChunkId(null)
                onInspectInDrawer(activeChunk.chunk_id)
              }}
              className="inline-flex items-center gap-1 text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            >
              <FileText className="h-3 w-3" />
              <span>Full text</span>
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
