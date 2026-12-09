import { useState } from 'react'
import { HelpCircle } from 'lucide-react'

interface TooltipTermProps {
  label: string
  explanation: string
}

export function TooltipTerm({ label, explanation }: TooltipTermProps) {
  const [open, setOpen] = useState(false)

  return (
    <span
      className="relative inline-flex items-center gap-1"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <span>{label}</span>
      <button
        type="button"
        aria-label={`Explain ${label}`}
        onClick={(e) => {
          e.stopPropagation()
          setOpen((prev) => !prev)
        }}
        onBlur={() => setOpen(false)}
        className="inline-flex items-center justify-center text-[var(--text-muted)] hover:text-[var(--text-primary)] focus:outline-none"
      >
        <HelpCircle className="h-3.5 w-3.5" strokeWidth={1.5} />
      </button>
      {open && (
        <span
          role="tooltip"
          className="surface-card absolute bottom-full left-0 z-40 mb-1.5 w-64 p-2.5 text-left text-xs leading-relaxed text-[var(--text-primary)]"
        >
          <span className="block font-medium">{label}</span>
          <span className="mt-0.5 block text-[var(--text-muted)]">{explanation}</span>
        </span>
      )}
    </span>
  )
}
