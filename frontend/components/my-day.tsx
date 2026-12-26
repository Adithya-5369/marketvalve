"use client"

import { useState } from "react"
import Link from "next/link"
import { formatDay, formatPrice, timeAgo } from "@/lib/format"
import { useLastVisit } from "@/lib/last-visit"
import { stockHref, useMyDay, type MyDayStock } from "@/lib/market"
import { useOwnSymbols } from "@/lib/user-data"
import { useAuth } from "@/components/auth-provider"
import { Button } from "@/components/ui/button"
import { Change, ErrorState, FreshnessTag, Panel, RowsSkeleton } from "@/components/panel"
import { GapNote, StockItems } from "@/components/stock-items"

const STOCKS_SHOWN = 5
const ITEMS_SHOWN = 2
const QUIET_SHOWN = 12

/** What matters today for the stocks the user owns or follows. Lookups and rules only: no AI, no prediction. */
export function MyDayPanel() {
  const { user } = useAuth()
  const { symbols, ready } = useOwnSymbols()
  const since = useLastVisit(user?.uid)
  const { data, error, isLoading, mutate } = useMyDay(symbols, since ?? null, ready && since !== undefined)
  const [all, setAll] = useState(false)

  if (ready && !symbols.length) {
    return (
      <Panel title="My day">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
          <p className="max-w-[62ch] text-sm text-muted-foreground">
            Add the stocks you own or follow. Each day you will see only what matters for them: filings, results, deals, news and big moves.
          </p>
          <div className="flex gap-2">
            <Button asChild size="sm">
              <Link href="/portfolio">Add holdings</Link>
            </Button>
            <Button asChild size="sm" variant="outline">
              <Link href="/watchlist">Add to watchlist</Link>
            </Button>
          </div>
        </div>
      </Panel>
    )
  }

  const stocks = data?.stocks || []
  const shown = all ? stocks : stocks.slice(0, STOCKS_SHOWN)
  const fresh = stocks.find(s => s.source)
  return (
    <Panel
      title="My day"
      flush
      aside={
        data && (
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>{since ? `You last looked ${timeAgo(since)}` : `Since the close before the last session, ${formatDay(data.from.slice(0, 10))}`}</span>
            {fresh && <FreshnessTag freshness={fresh.freshness} source={fresh.source} />}
          </span>
        )
      }
    >
      {data ? (
        <>
          {stocks.length > 0 ? (
            <ul className="divide-y">
              {shown.map(s => (
                <StockRow key={s.symbol} stock={s} />
              ))}
            </ul>
          ) : (
            <p className="px-4 pb-3 pt-1 text-sm">
              {data.gaps.length ? "Nothing found in the sources that answered." : "Nothing important for your stocks. You can close this tab."}
            </p>
          )}
          <div className="space-y-1.5 px-4 pb-3.5 pt-1 text-xs text-muted-foreground">
            {stocks.length > STOCKS_SHOWN && (
              <Button variant="outline" size="sm" className="mb-1.5 mt-1 h-8" aria-expanded={all} onClick={() => setAll(!all)}>
                {all ? "Show fewer" : `Show ${stocks.length - STOCKS_SHOWN} more`}
              </Button>
            )}
            {data.quiet.length > 0 && <p>Nothing important found: {listOf(data.quiet)}.</p>}
            {data.unpriced.length > 0 && <p className="text-warn">No current price: {listOf(data.unpriced)}.</p>}
            <GapNote gaps={data.gaps} />
          </div>
        </>
      ) : error && !isLoading ? (
        <ErrorState error={error} onRetry={() => mutate()} />
      ) : (
        <>
          <p className="px-4 pb-1 pt-1 text-sm text-muted-foreground" role="status">
            Checking filings, dates, deals and news for your stocks. The first check can take about 20 seconds.
          </p>
          <RowsSkeleton rows={3} />
        </>
      )}
    </Panel>
  )
}

function listOf(symbols: string[]) {
  const rest = symbols.length - QUIET_SHOWN
  return symbols.slice(0, QUIET_SHOWN).join(", ") + (rest > 0 ? ` and ${rest} more` : "")
}

function StockRow({ stock }: { stock: MyDayStock }) {
  const [open, setOpen] = useState(false)
  const items = open ? stock.items : stock.items.slice(0, ITEMS_SHOWN)
  const hidden = stock.items.length - ITEMS_SHOWN
  return (
    <li className="grid gap-x-6 gap-y-2 px-4 py-3 sm:grid-cols-[10rem_minmax(0,1fr)]">
      <div className="flex items-baseline justify-between gap-3 sm:block">
        <Link href={stockHref(stock.symbol)} className="font-medium hover:underline">
          {stock.symbol}
        </Link>
        <p className="text-sm">
          <Change value={stock.change_pct} /> <span className="ml-1 text-xs text-muted-foreground">{formatPrice(stock.last_price)}</span>
        </p>
      </div>
      <div className="min-w-0">
        {items.length > 0 ? (
          <StockItems items={items} />
        ) : (
          <p className="text-sm text-muted-foreground">
            A big move, but no filing, deal or headline was found.{" "}
            <Link href={stockHref(stock.symbol)} className="text-primary hover:underline">
              Look closer
            </Link>
          </p>
        )}
        {hidden > 0 && (
          <button type="button" aria-expanded={open} className="mt-2 text-xs text-primary hover:underline" onClick={() => setOpen(!open)}>
            {open ? "Show fewer" : `${hidden} more for ${stock.symbol}`}
          </button>
        )}
        {open && stock.more > 0 && <p className="mt-2 text-xs text-muted-foreground">{stock.more} older or smaller items are not listed.</p>}
      </div>
    </li>
  )
}
