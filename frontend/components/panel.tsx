import type { ReactNode } from "react"
import { ArrowDown, ArrowUp } from "lucide-react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { directionClass, formatPct } from "@/lib/format"
import type { Freshness } from "@/lib/market"

/** Page title with an optional one-line explanation and actions. */
export function PageHeader({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {children && <p className="mt-1 max-w-[70ch] text-sm text-muted-foreground">{children}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  )
}

/** A bordered section. `flush` removes the padding for tables and lists. */
export function Panel({
  title,
  aside,
  flush,
  className,
  children,
}: {
  title?: ReactNode
  aside?: ReactNode
  flush?: boolean
  className?: string
  children: ReactNode
}) {
  return (
    <section className={cn("min-w-0 rounded-lg border bg-card", className)}>
      {title && (
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 pb-1 pt-3.5">
          <h2 className="text-sm font-semibold">{title}</h2>
          {aside && <div className="text-xs text-muted-foreground">{aside}</div>}
        </div>
      )}
      <div className={flush ? "" : title ? "px-4 pb-4 pt-2.5" : "p-4"}>{children}</div>
    </section>
  )
}

/** One choice from a short list, e.g. a chart period or a filter. */
export function Segmented<T extends string>({
  label,
  options,
  value,
  onChange,
  className,
}: {
  label: string
  options: { value: T; label: string }[]
  value: T
  onChange: (value: T) => void
  className?: string
}) {
  return (
    <div role="group" aria-label={label} className={cn("inline-flex max-w-full overflow-x-auto rounded-md bg-muted p-0.5", className)}>
      {options.map(o => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className={cn(
            "h-7 whitespace-nowrap rounded px-2.5 text-xs font-medium transition-colors",
            o.value === value ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

/** A percentage change: arrow, sign and colour together. */
export function Change({ value, className }: { value: number | null | undefined; className?: string }) {
  const Arrow = value == null || value === 0 ? null : value > 0 ? ArrowUp : ArrowDown
  return (
    <span className={cn("inline-flex items-center gap-0.5 whitespace-nowrap", directionClass(value), className)}>
      {Arrow && <Arrow className="h-3 w-3 shrink-0" aria-hidden />}
      {formatPct(value)}
    </span>
  )
}

const FRESHNESS: Record<Freshness, { label: string; hint: string }> = {
  live: { label: "Live", hint: "From the exchange during this session" },
  delayed: { label: "Delayed", hint: "Usually about 15 minutes behind the exchange" },
  end_of_day: { label: "End of day", hint: "The last published closing value" },
  stale: { label: "Last known", hint: "The source is not responding; this is the last value received" },
  unavailable: { label: "Unavailable", hint: "The source has no value right now" },
}

const SOURCES: Record<string, string> = { nse_website: "NSE", yahoo_finance: "Yahoo Finance" }
export const sourceName = (source: string | null | undefined) => (source ? SOURCES[source] || source : "")

/** Says how old a price is and where it came from. Shown beside every set of prices. */
export function FreshnessTag({ freshness, source, className }: { freshness?: Freshness | null; source?: string | null; className?: string }) {
  if (!freshness) return null
  const { label, hint } = FRESHNESS[freshness] || FRESHNESS.unavailable
  return (
    <span title={hint} className={cn("inline-flex items-center gap-1.5 whitespace-nowrap text-xs text-muted-foreground", className)}>
      <span aria-hidden className={cn("h-1.5 w-1.5 rounded-full", freshness === "live" ? "bg-up" : freshness === "stale" ? "bg-warn" : "bg-muted-foreground")} />
      {label}
      {source && ` · ${sourceName(source)}`}
    </span>
  )
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="px-4 py-9 text-center">
      <p className="text-sm font-medium">{title}</p>
      {children && <div className="mx-auto mt-1 max-w-[52ch] text-sm text-muted-foreground">{children}</div>}
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error?: Error; onRetry?: () => void }) {
  return (
    <EmptyState
      title="This didn't load"
      action={
        onRetry && (
          <Button size="sm" variant="outline" onClick={onRetry}>
            Try again
          </Button>
        )
      }
    >
      {error?.message || "The data source is not responding right now."}
    </EmptyState>
  )
}

/** Placeholder rows with the height of real rows, so nothing jumps when data arrives. */
export function RowsSkeleton({ rows = 5, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("divide-y", className)} role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex h-11 items-center justify-between gap-6 px-4">
          <Skeleton className="h-3.5 w-28" />
          <Skeleton className="h-3.5 w-16" />
        </div>
      ))}
    </div>
  )
}
