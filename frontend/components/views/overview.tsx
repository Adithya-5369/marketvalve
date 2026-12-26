"use client"

import { useState } from "react"
import Link from "next/link"
import dynamic from "next/dynamic"
import { cn } from "@/lib/utils"
import { directionClass, formatCompact, formatMoney, formatNumber, formatPct, formatPrice, formatSigned, formatSignedMoney, timeAgo } from "@/lib/format"
import { stockHref, useIndexBoard, useIndexHistory, useNews, useNifty50, useQuotes, type IndexRange, type NewsItem, type StockRow } from "@/lib/market"
import { totalsOf, useValuedFunds, useValuedStocks, useWatchlist } from "@/lib/user-data"
import { getSafeHref } from "@/lib/safe-links"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Change, EmptyState, ErrorState, FreshnessTag, Panel, RowsSkeleton, Segmented } from "@/components/panel"
import { DivergingBars, Sparkline } from "@/components/charts/small"
import { MyDayPanel } from "@/components/my-day"

const IndexChart = dynamic(() => import("@/components/charts/index-chart"), {
  ssr: false,
  loading: () => <Skeleton className="h-[284px] sm:h-[324px]" />,
})

const RANGES: { value: IndexRange; label: string }[] = [
  { value: "1d", label: "1D" },
  { value: "1mo", label: "1M" },
  { value: "1y", label: "1Y" },
  { value: "5y", label: "5Y" },
]

export function Overview() {
  const [index, setIndex] = useState("NIFTY 50")
  return (
    <div className="grid gap-4">
      <h1 className="sr-only">Market overview</h1>
      <IndexStrip selected={index} onSelect={setIndex} />
      <MyDayPanel />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
        <MainChart index={index} />
        <div className="grid content-start gap-4 sm:grid-cols-2 lg:grid-cols-1">
          <YourPortfolio />
          <WatchlistPanel />
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Movers />
        <Sectors />
      </div>
      <Headlines />
    </div>
  )
}

function IndexStrip({ selected, onSelect }: { selected: string; onSelect: (key: string) => void }) {
  const { data, error, mutate } = useIndexBoard()
  if (error && !data) {
    return (
      <Panel flush>
        <ErrorState error={error} onRetry={() => mutate()} />
      </Panel>
    )
  }
  return (
    <div className="flex snap-x overflow-x-auto rounded-lg border bg-card lg:grid lg:grid-cols-5" role="group" aria-label="Indices">
      {!data &&
        Array.from({ length: 5 }, (_, i) => (
          <div key={i} className="h-[114px] min-w-[10.5rem] flex-1 space-y-2.5 border-r p-4 last:border-r-0">
            <Skeleton className="h-3.5 w-16" />
            <Skeleton className="h-5 w-24" />
          </div>
        ))}
      {data?.headline.map(ix => (
        <button
          key={ix.key}
          type="button"
          aria-pressed={ix.key === selected}
          onClick={() => onSelect(ix.key)}
          className={cn(
            "min-w-[10.5rem] flex-1 snap-start border-r px-4 pb-2 pt-3 text-left transition-colors last:border-r-0",
            ix.key === selected ? "bg-primary/[0.07]" : "hover:bg-accent/60",
          )}
        >
          <span className={cn("text-xs", ix.key === selected ? "font-medium text-primary" : "text-muted-foreground")}>{ix.name}</span>
          <span className="mt-0.5 flex items-baseline justify-between gap-2">
            <span className="font-semibold">{formatNumber(ix.last)}</span>
            <Change value={ix.change_pct} className="text-xs" />
          </span>
          <span className="mt-1.5 block h-7">{ix.line && <Sparkline values={ix.line} baseline={ix.previous_close} />}</span>
        </button>
      ))}
    </div>
  )
}

function MainChart({ index }: { index: string }) {
  const [range, setRange] = useState<IndexRange>("1d")
  const { data: board } = useIndexBoard()
  const { data, error, isLoading, mutate } = useIndexHistory(index, range)
  const level = board?.headline.find(h => h.key === index)
  return (
    <Panel
      title={
        <span className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          {level?.name || "Nifty 50"}
          {level && (
            <>
              <span className="text-xl font-semibold tracking-tight">{formatNumber(level.last)}</span>
              <span className={cn("text-sm font-normal", directionClass(level.change))}>
                {formatSigned(level.change)} ({formatPct(level.change_pct)})
              </span>
              <FreshnessTag freshness={level.freshness} source={level.source} className="font-normal" />
            </>
          )}
        </span>
      }
      aside={<Segmented label="Chart range" options={RANGES} value={range} onChange={setRange} />}
    >
      {data?.close.length ? (
        <div className={cn("transition-opacity", isLoading && "opacity-50")}>
          <IndexChart data={data} name={level?.name || index} previousClose={level?.previous_close ?? null} />
        </div>
      ) : error ? (
        <ErrorState error={error} onRetry={() => mutate()} />
      ) : (
        <Skeleton className="h-[284px] sm:h-[324px]" />
      )}
    </Panel>
  )
}

function YourPortfolio() {
  const stocks = useValuedStocks()
  const funds = useValuedFunds()
  const all = totalsOf([...stocks.rows, ...funds.rows])
  const today = totalsOf(stocks.rows)
  const loading = !stocks.ready || !funds.ready || ((stocks.pricing || funds.pricing) && all.value == null)
  const count = stocks.rows.length + funds.rows.length
  const best = stocks.rows.filter(r => r.dayChangePct != null).sort((a, b) => Math.abs(b.dayChangePct!) - Math.abs(a.dayChangePct!))[0]

  return (
    <Panel title="Your portfolio" aside={count > 0 && <Link href="/portfolio" className="text-primary hover:underline">View all</Link>}>
      {loading ? (
        <div className="space-y-3">
          <Skeleton className="h-7 w-36" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-full" />
        </div>
      ) : count === 0 ? (
        <div className="text-sm text-muted-foreground">
          <p>Add what you own to see its value and today&apos;s change here.</p>
          <Button asChild size="sm" className="mt-3">
            <Link href="/portfolio">Add holdings</Link>
          </Button>
        </div>
      ) : (
        <>
          <p className="text-2xl font-semibold tracking-tight">{formatMoney(all.value)}</p>
          <dl className="mt-3 space-y-1.5 text-sm">
            {stocks.rows.length > 0 && <SummaryRow label="Stocks today" money={today.dayChange} pct={today.dayChangePct} />}
            <SummaryRow label="Total return" money={all.pnl} pct={all.pnlPct} />
          </dl>
          {best && (
            <p className="mt-3 border-t pt-3 text-sm text-muted-foreground">
              Biggest move:{" "}
              <Link href={stockHref(best.id)} className="font-medium text-foreground hover:underline">
                {best.name}
              </Link>{" "}
              <Change value={best.dayChangePct} />
            </p>
          )}
          {all.unpriced > 0 && <p className="mt-2 text-xs text-warn">{all.unpriced} without a current price, not counted.</p>}
        </>
      )}
    </Panel>
  )
}

function SummaryRow({ label, money, pct }: { label: string; money: number | null; pct: number | null }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className={directionClass(money)}>
        {formatSignedMoney(money)} ({formatPct(pct)})
      </dd>
    </div>
  )
}

function WatchlistPanel() {
  const { items, ready } = useWatchlist()
  const { quotes, isLoading } = useQuotes(items)
  const shown = items.slice(0, 6)
  return (
    <Panel title="Watchlist" flush aside={items.length > 0 && <Link href="/watchlist" className="text-primary hover:underline">View all</Link>}>
      {!ready ? (
        <RowsSkeleton rows={4} />
      ) : !items.length ? (
        <div className="px-4 pb-4 pt-2 text-sm text-muted-foreground">
          <p>Follow stocks you don&apos;t own yet.</p>
          <Button asChild size="sm" variant="outline" className="mt-3">
            <Link href="/watchlist">Add stocks</Link>
          </Button>
        </div>
      ) : (
        <ul className="divide-y pt-1">
          {shown.map(symbol => {
            const q = quotes[symbol]
            return (
              <li key={symbol}>
                <Link href={stockHref(symbol)} className="flex h-11 items-center justify-between gap-3 px-4 text-sm hover:bg-accent/60">
                  <span className="truncate font-medium">{symbol}</span>
                  {q ? (
                    <span className="flex items-center gap-3">
                      {formatPrice(q.last_price)}
                      <Change value={q.change_pct} className="w-16 justify-end" />
                    </span>
                  ) : isLoading ? (
                    <Skeleton className="h-3.5 w-24" />
                  ) : (
                    <span className="text-xs text-muted-foreground">Price unavailable</span>
                  )}
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </Panel>
  )
}

const pctOf = (r: StockRow) => r.change_pct ?? 0

/** Gainers, losers and the most traded Nifty 50 shares by value. */
function Movers() {
  const { data, error, isLoading, mutate } = useNifty50()
  const rows = (data || []).filter(r => r.change_pct != null && r.last_price != null)
  const byChange = [...rows].sort((a, b) => pctOf(b) - pctOf(a))
  const up = rows.filter(r => pctOf(r) > 0).length
  const down = rows.filter(r => pctOf(r) < 0).length
  const value = (r: StockRow) => (r.volume ?? 0) * (r.last_price ?? 0)
  const active = [...rows].sort((a, b) => value(b) - value(a)).slice(0, 6)

  return (
    <Panel
      title="Nifty 50 movers"
      flush
      aside={
        rows.length > 0 && (
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="flex items-center gap-2">
              <span className="text-up">{up} up</span>
              <span aria-hidden className="flex h-1.5 w-24 gap-0.5 overflow-hidden rounded-full">
                <span className="bg-up" style={{ width: `${(up / rows.length) * 100}%` }} />
                <span className="flex-1 bg-input" />
                <span className="bg-down" style={{ width: `${(down / rows.length) * 100}%` }} />
              </span>
              <span className="text-down">{down} down</span>
            </span>
            <FreshnessTag freshness={rows[0].stale ? "stale" : rows[0].freshness} source={rows[0].source} />
          </span>
        )
      }
    >
      {isLoading && !data ? (
        <RowsSkeleton rows={6} />
      ) : !rows.length ? (
        <ErrorState error={error} onRetry={() => mutate()} />
      ) : (
        <div className="grid pt-1 md:grid-cols-3 md:divide-x">
          <MoverList title="Top gainers" rows={byChange.filter(r => pctOf(r) > 0).slice(0, 6)} empty="No share is up." />
          <MoverList title="Top losers" rows={byChange.filter(r => pctOf(r) < 0).slice(-6).reverse()} empty="No share is down." />
          <MoverList title="Most traded" rows={active} detail={r => `₹${formatCompact(value(r))}`} empty="Volume is unavailable." />
        </div>
      )}
    </Panel>
  )
}

function MoverList({ title, rows, detail, empty }: { title: string; rows: StockRow[]; detail?: (r: StockRow) => string; empty: string }) {
  return (
    <div className="min-w-0 border-t md:border-t-0">
      <h3 className="px-4 pb-1 pt-2.5 text-xs font-medium text-muted-foreground">{title}</h3>
      {!rows.length && <p className="px-4 py-3 text-sm text-muted-foreground">{empty}</p>}
      <ul className="pb-1.5">
        {rows.map(r => (
          <li key={r.symbol}>
            <Link href={stockHref(r.symbol)} className="flex items-center justify-between gap-3 px-4 py-1.5 text-sm hover:bg-accent/60">
              <span className="min-w-0">
                <span className="block truncate font-medium">{r.symbol}</span>
                <span className="block truncate text-xs text-muted-foreground">{detail ? detail(r) : r.name}</span>
              </span>
              <span className="shrink-0 text-right">
                <span className="block">{formatPrice(r.last_price)}</span>
                <Change value={r.change_pct} className="text-xs" />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Sectors() {
  const { data, error, mutate } = useIndexBoard()
  const rows = (data?.sectors || []).filter(s => s.change_pct != null).map(s => ({ label: s.name.replace(/^Nifty /, ""), value: s.change_pct! }))
  return (
    <Panel title="Sectors today" aside={data?.sectors[0] && <FreshnessTag freshness={data.sectors[0].freshness} source={data.sectors[0].source} />}>
      {rows.length ? (
        <DivergingBars rows={rows} />
      ) : error || data ? (
        <ErrorState error={error} onRetry={() => mutate()} />
      ) : (
        <div className="space-y-3.5">
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-4" />
          ))}
        </div>
      )}
    </Panel>
  )
}

/** The newest headlines, with at most three from one source, so that one busy publisher does not fill the list. */
function mixSources(news: NewsItem[], size: number): NewsItem[] {
  const used: Record<string, number> = {}
  return news.filter(n => (used[n.source] = (used[n.source] || 0) + 1) <= 3).slice(0, size)
}

function Headlines() {
  const { data, error, isLoading, mutate } = useNews()
  const items = mixSources(data?.items || [], 8)
  return (
    <Panel title="Headlines" flush aside={<Link href="/market-signals" className="text-primary hover:underline">All news</Link>}>
      {isLoading && !data ? (
        <RowsSkeleton rows={4} />
      ) : error && !data ? (
        <ErrorState error={error} onRetry={() => mutate()} />
      ) : !items.length ? (
        <EmptyState title="No headlines right now" />
      ) : (
        <ul className="grid gap-x-6 px-4 pb-3 md:grid-cols-2">
          {items.map(n => {
            const href = getSafeHref(n.link)
            return (
              <li key={n.link || n.title} className="border-t py-2.5 text-sm first:border-t-0 md:[&:nth-child(2)]:border-t-0">
                {href ? (
                  <a href={href} target="_blank" rel="noopener noreferrer" className="line-clamp-2 hover:underline">
                    {n.title}
                  </a>
                ) : (
                  <span className="line-clamp-2">{n.title}</span>
                )}
                <span className="mt-0.5 block text-xs text-muted-foreground">{[n.source, timeAgo(n.date)].filter(Boolean).join(" · ")}</span>
              </li>
            )
          })}
        </ul>
      )}
    </Panel>
  )
}
