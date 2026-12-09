import { useEffect, useMemo, useRef, useState } from 'react'
import { Calendar, ChevronLeft, ChevronRight } from 'lucide-react'
import {
  daysAgoIsoDate,
  formatDateDDMMYYYY,
  formatDateRangeDDMMYYYY,
  parseDDMMYYYYToIso,
  parseIsoDate,
  todayIsoDate,
  toIsoDate,
} from '../utils/displayFormatters'

interface DateRangePickerProps {
  startDate: string
  endDate: string
  onChange: (nextStart: string, nextEnd: string) => void
  label?: string
  prominent?: boolean
}

const WEEKDAYS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']
const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
]

export function DateRangePicker({
  startDate,
  endDate,
  onChange,
  label = 'Date Range',
  prominent = false,
}: DateRangePickerProps) {
  const [open, setOpen] = useState(false)
  const [selectingPhase, setSelectingPhase] = useState<'start' | 'end'>('start')
  const [startDraft, setStartDraft] = useState(() => formatDateDDMMYYYY(startDate))
  const [endDraft, setEndDraft] = useState(() => formatDateDDMMYYYY(endDate))
  const containerRef = useRef<HTMLDivElement>(null)

  const todayIso = todayIsoDate()
  const initialMonthDate = parseIsoDate(endDate) ?? new Date()
  const [viewYear, setViewYear] = useState(initialMonthDate.getFullYear())
  const [viewMonth, setViewMonth] = useState(initialMonthDate.getMonth())

  useEffect(() => {
    setStartDraft(formatDateDDMMYYYY(startDate))
  }, [startDate])

  useEffect(() => {
    setEndDraft(formatDateDDMMYYYY(endDate))
  }, [endDate])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    const onDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    window.addEventListener('keydown', onKey)
    document.addEventListener('mousedown', onDocClick)
    return () => {
      window.removeEventListener('keydown', onKey)
      document.removeEventListener('mousedown', onDocClick)
    }
  }, [open])

  const calendarDays = useMemo(() => {
    const firstOfMonth = new Date(viewYear, viewMonth, 1)
    const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate()
    // Monday-first offset (0 = Mon .. 6 = Sun)
    const leadingBlanks = (firstOfMonth.getDay() + 6) % 7
    const cells: (string | null)[] = []
    for (let i = 0; i < leadingBlanks; i++) cells.push(null)
    for (let d = 1; d <= daysInMonth; d++) {
      cells.push(toIsoDate(new Date(viewYear, viewMonth, d)))
    }
    return cells
  }, [viewYear, viewMonth])

  const applyRange = (nextStartRaw: string, nextEndRaw: string) => {
    const cappedEnd = nextEndRaw > todayIso ? todayIso : nextEndRaw
    const cappedStart = nextStartRaw > todayIso ? todayIso : nextStartRaw
    if (cappedStart > cappedEnd) {
      onChange(cappedEnd, cappedEnd)
    } else {
      onChange(cappedStart, cappedEnd)
    }
  }

  const handleDayClick = (iso: string) => {
    if (iso > todayIso) return
    if (selectingPhase === 'start') {
      const nextEnd = iso > endDate ? iso : endDate
      applyRange(iso, nextEnd)
      setSelectingPhase('end')
    } else {
      if (iso < startDate) {
        applyRange(iso, iso)
      } else {
        applyRange(startDate, iso)
      }
      setSelectingPhase('start')
      setOpen(false)
    }
  }

  const applyPreset = (daysBack: number) => {
    const end = todayIso
    const start = daysBack === 0 ? end : daysAgoIsoDate(daysBack, end)
    applyRange(start, end)
    const endObj = parseIsoDate(end) ?? new Date()
    setViewYear(endObj.getFullYear())
    setViewMonth(endObj.getMonth())
    setSelectingPhase('start')
  }

  const commitStartText = () => {
    const parsed = parseDDMMYYYYToIso(startDraft)
    if (!parsed || parsed > todayIso) {
      setStartDraft(formatDateDDMMYYYY(startDate))
      return
    }
    applyRange(parsed, parsed > endDate ? parsed : endDate)
  }

  const commitEndText = () => {
    const parsed = parseDDMMYYYYToIso(endDraft)
    if (!parsed || parsed > todayIso) {
      setEndDraft(formatDateDDMMYYYY(endDate))
      return
    }
    applyRange(startDate > parsed ? parsed : startDate, parsed)
  }

  const stepMonth = (delta: number) => {
    const next = new Date(viewYear, viewMonth + delta, 1)
    setViewYear(next.getFullYear())
    setViewMonth(next.getMonth())
  }

  const todayObj = new Date()
  const isAtCurrentMonth =
    viewYear > todayObj.getFullYear() ||
    (viewYear === todayObj.getFullYear() && viewMonth >= todayObj.getMonth())

  return (
    <div ref={containerRef} className="relative inline-block">
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className={
          prominent
            ? 'inline-flex items-center gap-2.5 rounded-[8px] border border-[var(--text-primary)] bg-[var(--bg-subtle)] px-3.5 py-2 text-xs font-medium text-[var(--text-primary)] hover:opacity-90'
            : 'chip inline-flex items-center gap-2 bg-[var(--bg-surface)] px-3 py-1.5 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]'
        }
      >
        <Calendar
          className={prominent ? 'h-4 w-4 text-[var(--text-primary)]' : 'h-3.5 w-3.5 text-[var(--text-muted)]'}
          strokeWidth={1.75}
        />
        <span className="font-mono-num">{formatDateRangeDDMMYYYY(startDate, endDate)}</span>
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Select DD/MM/YYYY date range"
          className="surface-card absolute right-0 z-40 mt-2 w-[310px] p-4"
        >
          {/* Presets */}
          <div className="flex flex-wrap gap-1.5 hairline-b pb-3">
            {[
              { label: '1W', days: 7 },
              { label: '1M', days: 30 },
              { label: '3M', days: 90 },
              { label: '6M', days: 180 },
              { label: 'Today', days: 0 },
            ].map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => applyPreset(p.days)}
                className="chip bg-[var(--bg-subtle)] px-2 py-1 font-mono-num text-[11px] text-[var(--text-primary)] hover:opacity-80"
              >
                {p.label}
              </button>
            ))}
          </div>

          {/* Typed DD/MM/YYYY inputs */}
          <div className="mt-3 grid grid-cols-2 gap-2">
            <div>
              <label className="block text-[10px] text-[var(--text-muted)]">
                Start (DD/MM/YYYY)
              </label>
              <input
                type="text"
                aria-label="Start date DD/MM/YYYY"
                value={startDraft}
                onChange={(e) => setStartDraft(e.target.value)}
                onBlur={commitStartText}
                onKeyDown={(e) => e.key === 'Enter' && commitStartText()}
                placeholder="DD/MM/YYYY"
                className={`chip mt-1 w-full bg-[var(--bg-surface)] px-2 py-1 font-mono-num text-xs text-[var(--text-primary)] ${
                  selectingPhase === 'start' ? 'outline outline-1 outline-[var(--text-primary)]' : ''
                }`}
              />
            </div>
            <div>
              <label className="block text-[10px] text-[var(--text-muted)]">
                End (DD/MM/YYYY)
              </label>
              <input
                type="text"
                aria-label="End date DD/MM/YYYY"
                value={endDraft}
                onChange={(e) => setEndDraft(e.target.value)}
                onBlur={commitEndText}
                onKeyDown={(e) => e.key === 'Enter' && commitEndText()}
                placeholder="DD/MM/YYYY"
                className={`chip mt-1 w-full bg-[var(--bg-surface)] px-2 py-1 font-mono-num text-xs text-[var(--text-primary)] ${
                  selectingPhase === 'end' ? 'outline outline-1 outline-[var(--text-primary)]' : ''
                }`}
              />
            </div>
          </div>

          {/* Month Nav */}
          <div className="mt-3 flex items-center justify-between">
            <button
              type="button"
              aria-label="Previous month"
              onClick={() => stepMonth(-1)}
              className="btn-ghost p-1"
            >
              <ChevronLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
            <span className="text-xs font-medium text-[var(--text-primary)]">
              {MONTH_NAMES[viewMonth]} {viewYear}
            </span>
            <button
              type="button"
              aria-label="Next month"
              disabled={isAtCurrentMonth}
              onClick={() => stepMonth(1)}
              className="btn-ghost p-1 disabled:opacity-30"
            >
              <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} />
            </button>
          </div>

          {/* Weekday Header */}
          <div className="mt-2 grid grid-cols-7 gap-1 text-center font-mono-num text-[10px] text-[var(--text-muted)]">
            {WEEKDAYS.map((wd) => (
              <div key={wd} className="py-1">
                {wd}
              </div>
            ))}
          </div>

          {/* Day Grid */}
          <div className="grid grid-cols-7 gap-1">
            {calendarDays.map((iso, idx) => {
              if (!iso) return <div key={`blank-${idx}`} className="h-7" />
              const isFuture = iso > todayIso
              const isBoundary = iso === startDate || iso === endDate
              const isInRange = iso > startDate && iso < endDate
              const dayNum = Number(iso.slice(8, 10))
              return (
                <button
                  key={iso}
                  type="button"
                  disabled={isFuture}
                  onClick={() => handleDayClick(iso)}
                  className={`h-7 rounded-[4px] font-mono-num text-[11px] transition-colors ${
                    isBoundary
                      ? 'bg-[var(--ink-btn-bg)] font-medium text-[var(--ink-btn-text)]'
                      : isInRange
                        ? 'bg-[var(--bg-subtle)] text-[var(--text-primary)]'
                        : isFuture
                          ? 'cursor-not-allowed text-[var(--text-muted)] opacity-30'
                          : 'text-[var(--text-primary)] hover:bg-[var(--bg-subtle)]'
                  }`}
                >
                  {dayNum}
                </button>
              )
            })}
          </div>

          <div className="mt-2 flex items-center justify-between text-[11px] text-[var(--text-muted)]">
            <span>
              {selectingPhase === 'start' ? 'Pick start date' : 'Pick end date'}
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="font-medium text-[var(--text-primary)] hover:underline"
            >
              Done
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
