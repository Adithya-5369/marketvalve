"use client"

import { Fragment, useState } from "react"
import Link from "next/link"
import { ChevronDown } from "lucide-react"
import { cn } from "@/lib/utils"
import { formatNumber, formatPrice } from "@/lib/format"
import { stockHref, useApi, type Scan, type ScanRow, type Signal } from "@/lib/market"
import { useStockHoldings, useWatchlist } from "@/lib/user-data"
import { useFeatures } from "@/lib/features"
import { EmptyState, ErrorState, PageHeader, Panel, Segmented } from "@/components/panel"
import { Direction, Evidence, Methodology, Provisional } from "@/components/signals"
import { RiskDisclaimer } from "@/components/risk-disclaimer"
import { Skeleton } from "@/components/ui/skeleton"

type Scope = "nifty50" | "mine"
type Filter = "all" | "bullish" | "bearish"
const MAX_OWN_STOCKS = 50 // limit of the /scan endpoint

export function ScannerView() {
  const [scope, setScope] = useState<Scope>("nifty50")
  const [filter, setFilter] = useState<Filter>("all")
  const { flags } = useFeatures()
  const holdings = useStockHoldings()
  const watchlist = useWatchlist()
  const own = Array.from(new Set([...holdings.items.map(h => h.symbol), ...watchlist.items])).sort().slice(0, MAX_OWN_STOCKS)
  const ownReady = holdings.ready && watchlist.ready

  const path = scope === "nifty50" ? "/scan?scope=nifty50" : ownReady && own.length ? `/scan?symbols=${encodeURIComponent(own.join(","))}` : null
  const { data, error, isLoading, mutate } = useApi<Scan>(path, { revalidateIfStale: false, dedupingInterval: 5 * 60_000 })

  const rows = (data?.alerts || [])
    .map(r => ({ ...r, signals: r.signals.filter(s => filter === "all" || s.direction === filter) }))
    .filter(r => r.signals.length)

  return (
    <>
      <PageHeader title="Scanner">
        Stocks whose latest daily bar shows a technical pattern, with what followed the same pattern in the past.
      </PageHeader>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented<Scope>
          label="Stocks to scan"
          value={scope}
          onChange={setScope}
          options={[
            { value: "nifty50", label: "Nifty 50" },
            { value: "mine", label: "Your stocks" },
          ]}
        />
        {flags.directional_signals && (
          <Segmented<Filter>
            label="Direction"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "all", label: "All patterns" },
              { value: "bullish", label: "Bullish" },
              { value: "bearish", label: "Bearish" },
            ]}
          />
        )}
        {data && (
          <p className="text-xs text-muted-foreground">
            {data.scanned} of {data.total_in_universe} scanned, {data.date}
            {data.stale && " (last result received)"}
          </p>
        )}
      </div>

      <Panel flush>
        {isLoading || (scope === "mine" && !ownReady) ? (
          <div role="status" className="space-y-4 p-4">
            <p className="text-sm text-muted-foreground">Reading two years of daily bars for each stock. The first scan can take a few seconds.</p>
            {Array.from({ length: 5 }, (_, i) => (
              <Skeleton key={i} className="h-5" />
            ))}
          </div>
        ) : scope === "mine" && !own.length ? (
          <EmptyState title="No stocks of yours to scan">
            Add stocks to your{" "}
            <Link href="/portfolio" className="text-primary hover:underline">
              portfolio
            </Link>{" "}
            or{" "}
            <Link href="/watchlist" className="text-primary hover:underline">
              watchlist
            </Link>{" "}
            first.
          </EmptyState>
        ) : error ? (
          <ErrorState error={error} onRetry={() => mutate()} />
        ) : !rows.length ? (
          <EmptyState title="No patterns on the latest bar">Nothing matches right now. Patterns appear on a few stocks a day at most.</EmptyState>
        ) : (
          <Results rows={rows} />
        )}
      </Panel>
      {data && rows.length > 0 && data.basis && (
        <p className="mt-3 text-xs text-muted-foreground">
          Uses daily bars. “Provisional” means today&apos;s session is still running and the pattern may be gone by the close.
        </p>
      )}
      <div className="mt-3 space-y-3">
        <Methodology text={data?.methodology} />
        <RiskDisclaimer />
      </div>
    </>
  )
}

const reading = (s: Signal) => s.evidence?.["20d"]?.confidence

function Results({ rows }: { rows: ScanRow[] }) {
  const [open, setOpen] = useState<string | null>(null)
  return (
    <div className="table-scroll">
      <table className="data-table min-w-[44rem]">
        <thead>
          <tr>
            <th>Stock</th>
            <th className="num">Close</th>
            <th className="num">RSI 14</th>
            <th>Pattern</th>
            <th>Evidence, 20 sessions</th>
            <th>
              <span className="sr-only">Details</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.flatMap(r =>
            r.signals.map(s => {
              const id = `${r.symbol}-${s.key}`
              const expanded = open === id
              return (
                <Fragment key={id}>
                  <tr className="hover:bg-accent/40">
                    <td>
                      <Link href={stockHref(r.symbol)} className="font-medium hover:underline">
                        {r.symbol}
                      </Link>
                    </td>
                    <td className="num">{formatPrice(r.price)}</td>
                    <td className="num">{formatNumber(r.rsi)}</td>
                    <td>
                      <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        {s.type}
                        <Direction signal={s} />
                        {!r.confirmed && <Provisional />}
                      </span>
                      <span className="block text-xs text-muted-foreground">{s.detail}</span>
                    </td>
                    <td className="first-letter:uppercase">{reading(s) || "–"}</td>
                    <td className="text-right">
                      {s.evidence && (
                        <button
                          type="button"
                          aria-expanded={expanded}
                          onClick={() => setOpen(expanded ? null : id)}
                          className="inline-flex h-8 items-center gap-1 rounded px-2 text-xs text-primary hover:bg-accent"
                        >
                          Evidence <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", expanded && "rotate-180")} />
                        </button>
                      )}
                    </td>
                  </tr>
                  {expanded && (
                    <tr>
                      <td colSpan={6} className="bg-muted/40">
                        <Evidence signal={s} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              )
            }),
          )}
        </tbody>
      </table>
    </div>
  )
}
