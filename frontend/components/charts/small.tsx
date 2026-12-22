import Link from "next/link"
import { cn } from "@/lib/utils"
import { formatNumber, formatPct } from "@/lib/format"

/** Today's path as a small line, with a dotted line at the previous close. Decorative: the numbers sit beside it. */
export function Sparkline({ values, baseline, className }: { values: number[]; baseline: number | null; className?: string }) {
  if (values.length < 2) return null
  const all = baseline == null ? values : [...values, baseline]
  const min = Math.min(...all)
  const span = Math.max(...all) - min || 1
  const y = (v: number) => 26 - ((v - min) / span) * 24
  const points = values.map((v, i) => `${((i / (values.length - 1)) * 100).toFixed(2)},${y(v).toFixed(2)}`).join(" ")
  const rising = values[values.length - 1] >= (baseline ?? values[0])
  return (
    <svg viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden className={cn("h-7 w-full", className)}>
      {baseline != null && (
        <line x1="0" x2="100" y1={y(baseline)} y2={y(baseline)} strokeDasharray="2 3" vectorEffect="non-scaling-stroke" className="stroke-input" />
      )}
      <polyline
        points={points}
        fill="none"
        strokeWidth="1.5"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
        className={rising ? "stroke-up" : "stroke-down"}
      />
    </svg>
  )
}

/** Bars growing left or right of a shared zero line, largest gain first. */
export function DivergingBars({ rows }: { rows: { label: string; value: number; href?: string }[] }) {
  const sorted = [...rows].sort((a, b) => b.value - a.value)
  const max = Math.max(...sorted.map(r => Math.abs(r.value)), 0.01)
  return (
    <ul className="space-y-0.5">
      {sorted.map(r => {
        const width = `${(Math.abs(r.value) / max) * 50}%`
        return (
          <li key={r.label} className="grid grid-cols-[6.5rem_1fr_4rem] items-center gap-3 rounded px-1 py-1 text-sm hover:bg-accent/60">
            {r.href ? (
              <Link href={r.href} className="truncate hover:underline">
                {r.label}
              </Link>
            ) : (
              <span className="truncate">{r.label}</span>
            )}
            <span aria-hidden className="relative h-3">
              <span className="absolute inset-y-[-4px] left-1/2 w-px bg-input" />
              <span
                className={cn("absolute inset-y-0", r.value >= 0 ? "left-1/2 rounded-r bg-up" : "right-1/2 rounded-l bg-down")}
                style={{ width }}
              />
            </span>
            <span className="text-right">{formatPct(r.value)}</span>
          </li>
        )
      })}
    </ul>
  )
}

/** Where the price sits between a low and a high. */
export function RangeBar({ low, high, value, label }: { low: number | null | undefined; high: number | null | undefined; value: number | null | undefined; label: string }) {
  if (low == null || high == null || value == null || high <= low) return <span className="text-muted-foreground">–</span>
  const at = Math.min(100, Math.max(0, ((value - low) / (high - low)) * 100))
  return (
    <div className="flex min-w-[11rem] items-center gap-2 text-xs" title={`${label}: ${formatNumber(low)} to ${formatNumber(high)}`}>
      <span className="text-muted-foreground">{formatNumber(low)}</span>
      <span aria-hidden className="relative h-1 min-w-10 flex-1 rounded-full bg-input">
        <span className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-card bg-primary" style={{ left: `${at}%` }} />
      </span>
      <span className="text-muted-foreground">{formatNumber(high)}</span>
    </div>
  )
}
