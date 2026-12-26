"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import dynamic from "next/dynamic"
import { Bell, Bot, Star } from "lucide-react"
import { cn } from "@/lib/utils"
import { directionClass, formatCompact, formatMoney, formatNumber, formatPct, formatPrice, formatQty, formatSigned, formatSignedMoney, timeAgo } from "@/lib/format"
import { cleanSymbol, isSymbol, useChart, useNews, useQuotes, useSymbolSearch, type ChartPeriod } from "@/lib/market"
import { useValuedStocks, useWatchlist } from "@/lib/user-data"
import { useFeatures } from "@/lib/features"
import { askAI } from "@/lib/chat"
import { getSafeHref } from "@/lib/safe-links"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Change, EmptyState, ErrorState, FreshnessTag, Panel, RowsSkeleton, Segmented } from "@/components/panel"
import { RangeBar } from "@/components/charts/small"
import { AISummary } from "@/components/ai-summary"
import { WhyMovedPanel } from "@/components/why-moved"
import { SignalsPanel } from "@/components/signals"
import type { Overlay } from "@/components/charts/price-chart"

const CHART_HEIGHT = "h-[388px] sm:h-[488px]"
const PriceChart = dynamic(() => import("@/components/charts/price-chart"), {
  ssr: false,
  loading: () => <Skeleton className={CHART_HEIGHT} />,
})

const PERIODS: { value: ChartPeriod; label: string }[] = [
  { value: "1d", label: "1D" },
  { value: "5d", label: "5D" },
  { value: "1mo", label: "1M" },
  { value: "3mo", label: "3M" },
  { value: "6mo", label: "6M" },
  { value: "1y", label: "1Y" },
  { value: "5y", label: "5Y" },
]
const OVERLAYS: { value: Overlay; label: string }[] = [
  { value: "volume", label: "Volume" },
  { value: "sma20", label: "20-day avg" },
  { value: "sma50", label: "50-day avg" },
  { value: "bands", label: "Bollinger" },
  { value: "rsi", label: "RSI" },
]
const RETURNS = [
  ["1w", "1 week"],
  ["1mo", "1 month"],
  ["3mo", "3 months"],
  ["1y", "1 year"],
] as const

const LAST_STOCK_KEY = "marketvalve-last-stock"

export function StockView({ stock }: { stock?: string }) {
  const [symbol, setSymbol] = useState(stock ? cleanSymbol(stock) : "")

  // Without a stock in the address, open the one viewed last.
  useEffect(() => {
    const saved = localStorage.getItem(LAST_STOCK_KEY) || ""
    const next = stock ? cleanSymbol(stock) : isSymbol(saved) ? saved : "RELIANCE"
    setSymbol(next)
    if (stock && isSymbol(next)) localStorage.setItem(LAST_STOCK_KEY, next)
  }, [stock])

  // The address can hold any text, and the page sends the symbol to the assistant.
  if (symbol && !isSymbol(symbol)) {
    return (
      <Panel>
        <EmptyState title="That is not an NSE symbol">Search by company name or symbol (Ctrl K).</EmptyState>
      </Panel>
    )
  }
  return <div className="space-y-4">{symbol && <Stock key={symbol} symbol={symbol} />}</div>
}

function Stock({ symbol }: { symbol: string }) {
  const { quotes, isLoading, refresh } = useQuotes([symbol])
  const { data: matches } = useSymbolSearch(symbol)
  const { data: daily } = useChart(symbol, "3mo")
  const quote = quotes[symbol]
  const name = matches?.find(m => m.symbol === symbol)?.name
  const stats = daily?.stats

  if (!isLoading && !quote && daily?.error) {
    return (
      <Panel>
        <EmptyState
          title={`No prices found for ${symbol}`}
          action={
            <Button size="sm" variant="outline" onClick={() => refresh()}>
              Try again
            </Button>
          }
        >
          Check the NSE symbol, or search by company name (Ctrl K). If the symbol is right, the data source may be down for the moment.
        </EmptyState>
      </Panel>
    )
  }

  return (
    <>
      <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{name || symbol}</h1>
          <p className="text-sm text-muted-foreground">NSE: {symbol}</p>
          {quote ? (
            <p className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <span className="text-3xl font-semibold tracking-tight">{formatPrice(quote.last_price)}</span>
              <span className={cn("text-sm", directionClass(quote.change))}>
                {formatSigned(quote.change)} ({formatPct(quote.change_pct)})
              </span>
              <FreshnessTag freshness={quote.freshness} source={quote.source} />
            </p>
          ) : isLoading ? (
            <Skeleton className="mt-3 h-8 w-52" />
          ) : (
            <p className="mt-2 text-sm text-warn">The current price is unavailable. The chart shows the last known history.</p>
          )}
        </div>
        <Actions symbol={symbol} />
      </header>

      <ChartPanel symbol={symbol} />
      <WhyMovedPanel symbol={symbol} />
      {daily && !daily.error && <AISummary symbol={symbol} />}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-4">
          <SignalsPanel symbol={symbol} />
          <StockNews symbol={symbol} />
        </div>
        <div className="min-w-0 space-y-4">
          <Position symbol={symbol} />
          <Panel title="Key figures">
            <dl className="space-y-2.5 text-sm">
              <Figure label="Day range">
                <RangeBar label="Day range" low={quote?.low} high={quote?.high} value={quote?.last_price} />
              </Figure>
              <Figure label="52-week range">
                <RangeBar label="52-week range" low={stats?.low_52w} high={stats?.high_52w} value={quote?.last_price ?? daily?.lastPrice} />
              </Figure>
              <Figure label="Open">{formatPrice(quote?.open)}</Figure>
              <Figure label="Previous close">{formatPrice(quote?.previous_close)}</Figure>
              <Figure label="Volume today">{formatCompact(quote?.volume)}</Figure>
              <Figure label="20-day average volume">{formatCompact(stats?.avg_volume_20d)}</Figure>
              {RETURNS.map(([key, label]) => (
                <Figure key={key} label={`${label} change`}>
                  <Change value={stats?.returns[key]} />
                </Figure>
              ))}
            </dl>
            {daily?.priceBasis && <p className="mt-3 text-xs text-muted-foreground">Price changes are {daily.priceBasis}.</p>}
          </Panel>
        </div>
      </div>
    </>
  )
}

function Figure({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <dt className="shrink-0 text-muted-foreground">{label}</dt>
      <dd className="text-right">{children}</dd>
    </div>
  )
}

function Actions({ symbol }: { symbol: string }) {
  const { has, add, remove, ready } = useWatchlist()
  const { flags } = useFeatures()
  const watching = has(symbol)
  return (
    <div className="flex flex-wrap gap-2">
      <Button variant="outline" size="sm" disabled={!ready} aria-pressed={watching} onClick={() => (watching ? remove(symbol) : add(symbol))}>
        <Star className={watching ? "fill-current text-primary" : ""} /> {watching ? "Watching" : "Watch"}
      </Button>
      <Button asChild variant="outline" size="sm">
        <Link href={`/price-alerts?stock=${encodeURIComponent(symbol)}`}>
          <Bell /> Set alert
        </Link>
      </Button>
      <Button
        size="sm"
        onClick={() =>
          askAI(
            flags.ai_suggestions
              ? `Give me a full analysis of ${symbol}: price action, technical signals, recent filings, deals and news.`
              : `Summarise the recent price action, filings, deals and news for ${symbol}.`,
          )
        }
      >
        <Bot /> Explain with AI
      </Button>
    </div>
  )
}

function ChartPanel({ symbol }: { symbol: string }) {
  const [period, setPeriod] = useState<ChartPeriod>("6mo")
  const [style, setStyle] = useState<"candles" | "line">("candles")
  const [overlays, setOverlays] = useState<Overlay[]>(["volume", "sma20", "sma50"])
  const { data, error, isLoading, mutate } = useChart(symbol, period)
  const usable = data && !data.error && data.dates?.length ? data : null
  const intraday = period === "1d" || period === "5d"

  return (
    <Panel>
      <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <Segmented label="Period" options={PERIODS} value={period} onChange={setPeriod} />
        <Segmented
          label="Chart style"
          options={[
            { value: "candles", label: "Candles" },
            { value: "line", label: "Line" },
          ]}
          value={style}
          onChange={setStyle}
        />
        <div className="flex flex-wrap gap-1" role="group" aria-label="Indicators">
          {OVERLAYS.filter(o => !intraday || o.value === "volume").map(o => {
            const on = overlays.includes(o.value)
            return (
              <button
                key={o.value}
                type="button"
                aria-pressed={on}
                onClick={() => setOverlays(on ? overlays.filter(x => x !== o.value) : [...overlays, o.value])}
                className={cn(
                  "h-7 rounded-md border px-2 text-xs transition-colors",
                  on ? "border-primary/50 bg-primary/10 text-primary" : "text-muted-foreground hover:text-foreground",
                )}
              >
                {o.label}
              </button>
            )
          })}
        </div>
      </div>
      {usable ? (
        <PriceChart
          data={usable}
          style={style}
          overlays={overlays}
          label={`${symbol} price chart, latest close ${formatNumber(usable.ohlc.close.at(-1))}`}
        />
      ) : isLoading ? (
        <Skeleton className={CHART_HEIGHT} />
      ) : (
        <div className={cn("flex items-center justify-center", CHART_HEIGHT)}>
          <ErrorState error={error || new Error(data?.error || "No bars for this period.")} onRetry={() => mutate()} />
        </div>
      )}
      {usable && (
        <p className="mt-3 flex flex-wrap gap-x-3 text-xs text-muted-foreground">
          <FreshnessTag freshness={usable.freshness} />
          <span>{usable.source}</span>
          {usable.lastCandleComplete === false && <span>The last candle is today&apos;s session and is still changing.</span>}
        </p>
      )}
    </Panel>
  )
}

function Position({ symbol }: { symbol: string }) {
  const { rows, ready } = useValuedStocks()
  const own = rows.find(r => r.id === symbol)
  if (!ready || !own) return null
  return (
    <Panel title="Your position" aside={<Link href="/portfolio" className="text-primary hover:underline">Portfolio</Link>}>
      <dl className="space-y-2.5 text-sm">
        <Figure label="Quantity">
          {formatQty(own.qty)} at {formatPrice(own.avgPrice)}
        </Figure>
        <Figure label="Current value">{formatMoney(own.value)}</Figure>
        <Figure label="Today">
          <span className={directionClass(own.dayChange)}>{formatSignedMoney(own.dayChange)}</span>
        </Figure>
        <Figure label="Total return">
          <span className={directionClass(own.pnl)}>
            {formatSignedMoney(own.pnl)} ({formatPct(own.pnlPct)})
          </span>
        </Figure>
      </dl>
    </Panel>
  )
}

function StockNews({ symbol }: { symbol: string }) {
  const { data, error, isLoading, mutate } = useNews(symbol)
  const items = (data?.items || []).slice(0, 6)
  return (
    <Panel title={`News about ${symbol}`} flush>
      {isLoading ? (
        <RowsSkeleton rows={3} />
      ) : error ? (
        <ErrorState error={error} onRetry={() => mutate()} />
      ) : !items.length ? (
        <p className="px-4 pb-4 pt-1 text-sm text-muted-foreground">No recent headline names this company.</p>
      ) : (
        <ul className="divide-y pt-1">
          {items.map(n => {
            const href = getSafeHref(n.link)
            return (
              <li key={n.link || n.title} className="px-4 py-2.5 text-sm">
                {href ? (
                  <a href={href} target="_blank" rel="noopener noreferrer" className="hover:underline">
                    {n.title}
                  </a>
                ) : (
                  n.title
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
