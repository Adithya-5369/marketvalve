"use client"

import type { ReactNode } from "react"
import { formatDay, formatPct } from "@/lib/format"
import { useMarketStatus, useWhyMoved, type WhyMoved } from "@/lib/market"
import { Change, ErrorState, Panel } from "@/components/panel"
import { GapNote, StockItems } from "@/components/stock-items"
import { Skeleton } from "@/components/ui/skeleton"

/** One plain sentence. It reports what was published nearby and never claims a cause. */
function verdictText(w: WhyMoved): string {
  switch (w.verdict) {
    case "found":
      return "This was published around the move. The timing fits, but that does not prove it is the reason."
    case "sector":
      return `No company news was found. Its sector, ${w.sector?.name}, moved the same way (${formatPct(w.sector?.change_pct)}).`
    case "market":
      return `No company news was found. The whole market moved the same way (${w.market?.name} ${formatPct(w.market?.change_pct)}).`
    case "small_move":
      return "A move under 1% is normal and usually has no special reason."
    case "no_clear_reason":
      return "No clear reason found in NSE filings, deals, dates or news headlines."
    case "incomplete":
      return "No reason found yet, but not every source answered."
    default:
      return "Today's change is not available, so there is nothing to explain."
  }
}

/** What was published around the latest session's move, next to the market and the sector. */
export function WhyMovedPanel({ symbol }: { symbol: string }) {
  const { data, error, isLoading, mutate } = useWhyMoved(symbol)
  const { data: market } = useMarketStatus()
  return (
    <Panel title="Why did it move?" aside={data && `Session of ${formatDay(data.session_date)}`}>
      {data ? (
        <div className="space-y-4">
          <p className="max-w-[75ch] text-sm">
            <Change value={data.change_pct} className="mr-2 font-medium" />
            {verdictText(data)}
          </p>
          {data.reasons.length > 0 && <StockItems items={data.reasons} />}
          <dl className="flex flex-wrap gap-x-6 gap-y-1.5 text-sm">
            {data.market && <Fact label={data.market.name}>{<Change value={data.market.change_pct} />}</Fact>}
            {data.sector && <Fact label={`Sector: ${data.sector.name}`}>{<Change value={data.sector.change_pct} />}</Fact>}
            {data.volume_ratio != null && (
              <Fact label={market?.is_open ? "Volume so far" : "Volume"}>{data.volume_ratio} times its 20-day average</Fact>
            )}
          </dl>
          {data.after_close.length > 0 && (
            <Group title="Published after the close, so not yet in the price">
              <StockItems items={data.after_close} />
            </Group>
          )}
          {data.upcoming.length > 0 && (
            <Group title="Coming up">
              <StockItems items={data.upcoming} />
            </Group>
          )}
          <GapNote gaps={data.gaps} />
        </div>
      ) : error && !isLoading ? (
        <ErrorState error={error} onRetry={() => mutate()} />
      ) : (
        <div role="status" aria-label="Looking for reasons" className="space-y-2.5">
          <Skeleton className="h-4 w-full max-w-[56ch]" />
          <Skeleton className="h-4 w-full max-w-[44ch]" />
          <Skeleton className="h-4 w-full max-w-[30ch]" />
        </div>
      )}
    </Panel>
  )
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex gap-2">
      <dt className="text-muted-foreground">{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="border-t pt-3">
      <h3 className="mb-2.5 text-xs font-medium text-muted-foreground">{title}</h3>
      {children}
    </div>
  )
}
