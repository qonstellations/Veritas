import type { SimulationPoint } from '../types/veritas'
import { formatHumanDate } from '../utils/displayFormatters'

interface EquityCurveChartProps {
  points: SimulationPoint[]
  title: string
  companyName: string
}

export function EquityCurveChart({ points, title, companyName }: EquityCurveChartProps) {
  if (points.length === 0) {
    return (
      <div className="surface-card flex h-56 items-center justify-center text-sm text-[var(--text-muted)]">
        Run a history test above to view how practice money would have grown.
      </div>
    )
  }

  const width = 760
  const height = 220
  const padLeft = 58
  const padRight = 18
  const padTop = 18
  const padBottom = 30
  const innerW = width - padLeft - padRight
  const innerH = height - padTop - padBottom

  const allValues = points.flatMap((p) => [p.portfolio_nav, p.nifty50_nav])
  const minVal = Math.min(...allValues)
  const maxVal = Math.max(...allValues)
  const span = Math.max(maxVal - minVal, 1)
  const yMin = minVal - span * 0.1
  const yMax = maxVal + span * 0.1

  const xFor = (idx: number) =>
    points.length === 1
      ? padLeft + innerW / 2
      : padLeft + (idx / (points.length - 1)) * innerW

  const yFor = (val: number) =>
    padTop + innerH - ((val - yMin) / Math.max(yMax - yMin, 1)) * innerH

  const portfolioPath = points
    .map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${xFor(idx).toFixed(1)} ${yFor(p.portfolio_nav).toFixed(1)}`)
    .join(' ')

  const niftyPath = points
    .map((p, idx) => `${idx === 0 ? 'M' : 'L'} ${xFor(idx).toFixed(1)} ${yFor(p.nifty50_nav).toFixed(1)}`)
    .join(' ')

  const ticks = [yMin, (yMin + yMax) / 2, yMax]

  return (
    <div className="surface-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
        <div>
          <h3 className="text-sm font-medium text-[var(--text-primary)]">
            {title} · {companyName} vs. Nifty 50
          </h3>
          <p className="text-xs text-[var(--text-muted)]">
            Tested step by step using only past information available on each date
          </p>
        </div>
        <div className="flex items-center gap-4 text-xs">
          <span className="inline-flex items-center gap-1.5 text-[var(--text-primary)]">
            <span className="inline-block h-0.5 w-4 bg-[var(--text-primary)]" />
            Practice Portfolio
          </span>
          <span className="inline-flex items-center gap-1.5 text-[var(--text-muted)]">
            <span className="inline-block h-0.5 w-4 border-t border-dashed border-[var(--text-muted)]" />
            Nifty 50 Index
          </span>
        </div>
      </div>

      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-52 w-full overflow-visible"
        role="img"
        aria-label={`History chart for ${companyName} compared to Nifty 50`}
      >
        {ticks.map((tick, idx) => {
          const y = yFor(tick)
          return (
            <g key={idx}>
              <line
                x1={padLeft}
                y1={y}
                x2={width - padRight}
                y2={y}
                stroke="var(--border)"
                strokeWidth="1"
              />
              <text
                x={padLeft - 8}
                y={y + 3}
                textAnchor="end"
                className="font-mono-num fill-[var(--text-muted)] text-[10px]"
              >
                ₹{(tick / 100000).toFixed(2)}L
              </text>
            </g>
          )
        })}

        <path
          d={niftyPath}
          fill="none"
          stroke="var(--text-muted)"
          strokeWidth="1.5"
          strokeDasharray="4 4"
        />
        <path
          d={portfolioPath}
          fill="none"
          stroke="var(--text-primary)"
          strokeWidth="2"
        />

        {points.map((p, idx) => (
          <circle
            key={p.as_of}
            cx={xFor(idx)}
            cy={yFor(p.portfolio_nav)}
            r="2.5"
            fill="var(--text-primary)"
          />
        ))}

        <text
          x={padLeft}
          y={height - 6}
          textAnchor="start"
          className="font-mono-num fill-[var(--text-muted)] text-[10px]"
        >
          {formatHumanDate(points[0].as_of, true)}
        </text>
        <text
          x={width - padRight}
          y={height - 6}
          textAnchor="end"
          className="font-mono-num fill-[var(--text-muted)] text-[10px]"
        >
          {formatHumanDate(points[points.length - 1].as_of, true)}
        </text>
      </svg>
    </div>
  )
}
