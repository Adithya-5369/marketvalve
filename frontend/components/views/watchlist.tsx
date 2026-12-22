"use client"

import { useState } from "react"
import Link from "next/link"
import { Bell, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { directionClass, formatCompact, formatPrice, formatSigned } from "@/lib/format"
import { stockHref, useQuotes } from "@/lib/market"
import { useWatchlist } from "@/lib/user-data"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Change, EmptyState, ErrorState, FreshnessTag, PageHeader, Panel, RowsSkeleton, Segmented } from "@/components/panel"
import { RangeBar } from "@/components/charts/small"
import { SymbolInput } from "@/components/symbol-input"

type Sort = "added" | "gain" | "loss"

export function WatchlistView() {
  const { items, ready, has, add, remove, update } = useWatchlist()
  const { quotes, isLoading, error, refresh } = useQuotes(items)
  const [query, setQuery] = useState("")
  const [sort, setSort] = useState<Sort>("added")

  const pct = (s: string) => quotes[s]?.change_pct ?? null
  const shown = [...items]
  if (sort !== "added") {
    // Stocks without a price go last in both orders.
    if (sort === "gain") shown.sort((a, b) => (pct(b) ?? -1e9) - (pct(a) ?? -1e9))
    else shown.sort((a, b) => (pct(a) ?? 1e9) - (pct(b) ?? 1e9))
  }
  const first = Object.values(quotes)[0]

  function follow(symbol: string) {
    setQuery("")
    if (has(symbol)) return toast(`${symbol} is already on your watchlist`)
    add(symbol)
  }

  function unfollow(symbol: string) {
    const at = items.indexOf(symbol)
    remove(symbol)
    toast(`Removed ${symbol}`, {
      action: { label: "Undo", onClick: () => update(all => (all.includes(symbol) ? all : [...all.slice(0, at), symbol, ...all.slice(at)])) },
    })
  }

  return (
    <>
      <PageHeader title="Watchlist" />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <SymbolInput value={query} onChange={setQuery} onSelect={follow} placeholder="Add a company or NSE symbol" className="w-full max-w-sm" />
        {items.length > 1 && (
          <Segmented<Sort>
            label="Sort"
            value={sort}
            onChange={setSort}
            options={[
              { value: "added", label: "As added" },
              { value: "gain", label: "Top gainers" },
              { value: "loss", label: "Top losers" },
            ]}
          />
        )}
      </div>
      <Panel flush>
        {!ready ? (
          <RowsSkeleton />
        ) : !items.length ? (
          <EmptyState title="Your watchlist is empty">Search above to follow a stock. Its price then also shows on the overview.</EmptyState>
        ) : error && !first ? (
          <ErrorState error={error} onRetry={refresh} />
        ) : (
          <div className="table-scroll">
            <table className="data-table sm:min-w-[46rem]">
              <thead>
                <tr>
                  <th>Stock</th>
                  <th className="num">Price</th>
                  <th className="num max-sm:hidden">Change</th>
                  <th className="num">%</th>
                  <th className="max-sm:hidden">Day range</th>
                  <th className="num max-sm:hidden">Volume</th>
                  <th>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {shown.map(symbol => {
                  const q = quotes[symbol]
                  return (
                    <tr key={symbol} className="hover:bg-accent/40">
                      <td>
                        <Link href={stockHref(symbol)} className="font-medium hover:underline">
                          {symbol}
                        </Link>
                      </td>
                      {q ? (
                        <>
                          <td className="num font-medium">{formatPrice(q.last_price)}</td>
                          <td className={cn("num max-sm:hidden", directionClass(q.change))}>{formatSigned(q.change)}</td>
                          <td className="num">
                            <Change value={q.change_pct} />
                          </td>
                          <td className="max-sm:hidden">
                            <RangeBar label="Day range" low={q.low} high={q.high} value={q.last_price} />
                          </td>
                          <td className="num max-sm:hidden">{formatCompact(q.volume)}</td>
                        </>
                      ) : (
                        <td colSpan={5} className="text-right text-xs text-warn">
                          {isLoading ? <Skeleton className="ml-auto h-4 w-40" /> : "Price unavailable. Check the symbol, or try again later."}
                        </td>
                      )}
                      <td className="whitespace-nowrap text-right">
                        <Button asChild variant="ghost" size="icon" className="h-8 w-8 text-muted-foreground">
                          <Link href={`/price-alerts?stock=${encodeURIComponent(symbol)}`} aria-label={`Set an alert for ${symbol}`}>
                            <Bell />
                          </Link>
                        </Button>
                        <Button variant="ghost" size="icon" className="h-8 w-8 text-muted-foreground hover:text-destructive" aria-label={`Remove ${symbol}`} onClick={() => unfollow(symbol)}>
                          <Trash2 />
                        </Button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
      {first && <FreshnessTag freshness={first.freshness} source={first.source} className="mt-3" />}
    </>
  )
}
