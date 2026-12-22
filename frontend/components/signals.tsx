"use client"

import { cn } from "@/lib/utils"
import { formatDay, formatPct } from "@/lib/format"
import { useSignals, type Signal } from "@/lib/market"
import { useFeatures } from "@/lib/features"
import { ErrorState, Panel } from "@/components/panel"
import { RiskDisclaimer } from "@/components/risk-disclaimer"
import { Skeleton } from "@/components/ui/skeleton"

/** The direction label. Shown only while the directional_signals flag is on. */
export function Direction({ signal }: { signal: Signal }) {
  const { flags } = useFeatures()
  if (!flags.directional_signals || signal.direction === "neutral") return null
  const bullish = signal.direction === "bullish"
  return <span className={cn("text-xs font-medium", bullish ? "text-up" : "text-down")}>{bullish ? "Bullish pattern" : "Bearish pattern"}</span>
}

/** Marks a signal that rests on today's unfinished candle. */
export function Provisional() {
  return (
    <span className="rounded border border-warn/40 px-1.5 text-xs text-warn" title="Based on today's unfinished session; it may disappear by the close">
      Provisional
    </span>
  )
}

/** What happened after earlier occurrences, next to the stock's normal return. */
export function Evidence({ signal }: { signal: Signal }) {
  if (!signal.evidence) return null
  const horizons = Object.entries(signal.evidence)
  return (
    <div className="table-scroll">
      <table className="data-table text-xs">
        <thead>
          <tr>
            <th>After</th>
            <th className="num">Past cases</th>
            <th className="num">Average return</th>
            <th className="num">Stock&apos;s usual return</th>
            <th className="num">Difference, 95% range</th>
            <th>Reading</th>
          </tr>
        </thead>
        <tbody>
          {horizons.map(([key, e]) => (
            <tr key={key}>
              <td className="whitespace-nowrap">{key.replace(/d$/, " sessions")}</td>
              <td className="num">{e.events}</td>
              <td className="num">{formatPct(e.avg_return_pct)}</td>
              <td className="num">{formatPct(e.baseline_avg_return_pct)}</td>
              <td className="num">{e.edge_ci95_pct ? `${formatPct(e.edge_ci95_pct[0])} to ${formatPct(e.edge_ci95_pct[1])}` : "Too few cases"}</td>
              <td className="whitespace-nowrap first-letter:uppercase">{e.confidence}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Methodology({ text }: { text?: string | null }) {
  if (!text) return null
  return (
    <details className="text-xs text-muted-foreground">
      <summary className="cursor-pointer hover:text-foreground">How this is measured</summary>
      <p className="mt-1.5 max-w-[80ch] leading-relaxed">{text}</p>
    </details>
  )
}

export function SignalsPanel({ symbol }: { symbol: string }) {
  const { data, error, isLoading, mutate } = useSignals(symbol)
  return (
    <Panel title="Technical signals" aside={data && `Daily bars to ${formatDay(data.as_of)}`}>
      {isLoading ? (
        <Skeleton className="h-16" />
      ) : error ? (
        <ErrorState error={error} onRetry={() => mutate()} />
      ) : (
        <div className="space-y-4">
          {!data?.signals.length && (
            <p className="text-sm text-muted-foreground">No signal on the latest bar. That is the normal state for most stocks on most days.</p>
          )}
          {data?.signals.map(s => (
            <div key={s.key} className="space-y-2">
              <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <span className="font-medium">{s.type}</span>
                <Direction signal={s} />
                {!data.confirmed && <Provisional />}
                <span className="text-muted-foreground">{s.detail}</span>
              </p>
              <Evidence signal={s} />
            </div>
          ))}
          {!!data?.signals.length && <Methodology text={data.methodology} />}
          <RiskDisclaimer />
        </div>
      )}
    </Panel>
  )
}
