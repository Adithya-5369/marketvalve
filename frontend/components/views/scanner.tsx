"use client"

import { Fragment, useState, type ReactNode } from "react"
import Link from "next/link"
import { CalendarDays, ChevronDown, ChevronsUpDown } from "lucide-react"
import { cn } from "@/lib/utils"
import { DASH, formatDay, formatPct, formatPrice } from "@/lib/format"
import { stockHref, useApi, type Scan, type ScanRow, type Signal } from "@/lib/market"
import { useStockHoldings, useWatchlist } from "@/lib/user-data"
import { useFeatures } from "@/lib/features"
import { Button } from "@/components/ui/button"
import { RangeBar } from "@/components/charts/small"
import { Change, EmptyState, ErrorState, PageHeader, Panel, Segmented, sourceName } from "@/components/panel"
import { GapNote } from "@/components/stock-items"
import { Direction, Evidence, Methodology, Provisional } from "@/components/signals"
import { RiskDisclaimer } from "@/components/risk-disclaimer"
import { Skeleton } from "@/components/ui/skeleton"

type Scope = "nifty50" | "mine"
type Show = "patterns" | "all"
type Filter = "all" | "bullish" | "bearish"
const MAX_OWN_STOCKS = 50 // limit of the /scan endpoint

export function ScannerView() {
  const [scope, setScope] = useState<Scope>("nifty50")
  const [show, setShow] = useState<Show>("patterns")
  const [filter, setFilter] = useState<Filter>("all")
  const { flags } = useFeatures()
  const holdings = useStockHoldings()
  const watchlist = useWatchlist()
  const own = Array.from(new Set([...holdings.items.map(h => h.symbol), ...watchlist.items])).sort().slice(0, MAX_OWN_STOCKS)
  const ownReady = holdings.ready && watchlist.ready

  const path = scope === "nifty50" ? "/scan?scope=nifty50" : ownReady && own.length ? `/scan?symbols=${encodeURIComponent(own.join(","))}` : null
  const { data, error, isLoading, mutate } = useApi<Scan>(path, { revalidateIfStale: false, dedupingInterval: 5 * 60_000 })

  const withPattern = (data?.alerts || [])
    .map(r => ({ ...r, signals: r.signals.filter(s => filter === "all" || s.direction === filter) }))
    .filter(r => r.signals.length)
  const rows = !data ? [] : show === "all" ? [...data.alerts, ...data.others] : withPattern

  return (
    <>
      <PageHeader title="Scanner">
        Which stocks stand out on their latest daily bar, what each pattern means, and what followed it in the past.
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
        {data && (
          <Segmented<Show>
            label="Stocks to show"
            value={show}
            onChange={setShow}
            options={[
              { value: "patterns", label: `With a pattern (${data.alerts.length})` },
              { value: "all", label: `All stocks (${data.alerts.length + data.others.length})` },
            ]}
          />
        )}
        {flags.directional_signals && show === "patterns" && (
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

      {data && data.breadth.stocks > 1 && <Breadth data={data} />}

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
          <EmptyState title="No patterns on the latest bar">Patterns appear on a few stocks a day at most. Choose “All stocks” to see the figures of every stock.</EmptyState>
        ) : (
          <Results rows={rows} asOf={data?.as_of ?? null} nifty={data?.nifty_1mo_pct ?? null} eventsKnown={!data?.gaps.length} />
        )}
      </Panel>
      {data && rows.length > 0 && (
        <div className="mt-3 max-w-[90ch] space-y-1.5 text-xs text-muted-foreground">
          <p>
            Volume is compared with the average of the 20 sessions before.
            {rows.some(r => !r.confirmed) && " Today’s session is still running, so its volume is not complete and a pattern marked “Provisional” may be gone by the close."}
          </p>
          <GapNote gaps={data.gaps} />
          {data.failed.length > 0 && <p className="text-warn">No prices received: {data.failed.join(", ")}.</p>}
          {data.too_new.length > 0 && <p>Too little history to scan: {data.too_new.join(", ")}.</p>}
        </div>
      )}
      <div className="mt-3 space-y-3">
        <Methodology text={data?.methodology} />
        <RiskDisclaimer />
      </div>
    </>
  )
}

const reading = (s: Signal) => s.evidence?.["20d"]?.confidence

/** What the scanned stocks did together, so one stock's move can be read against the rest. */
function Breadth({ data }: { data: Scan }) {
  const b = data.breadth
  const figures = [
    { label: "Latest session", value: `${b.up} up, ${b.down} down` },
    { label: "Above 50-day average", value: `${b.above_sma50} of ${b.stocks}` },
    { label: "Above 200-day average", value: b.with_sma200 ? `${b.above_sma200} of ${b.with_sma200}` : DASH },
    { label: `Within ${b.near_pct}% of 52-week high`, value: String(b.near_high) },
    { label: `Within ${b.near_pct}% of 52-week low`, value: String(b.near_low) },
    { label: "Over twice usual volume", value: String(b.unusual_volume) },
  ]
  return (
    <Panel className="mb-4" title={data.scope === "Your stocks" ? "Your stocks together" : "The Nifty 50 together"} aside={`Daily bars to ${formatDay(data.as_of)} · ${sourceName(data.source)}`}>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3 xl:grid-cols-6">
        {figures.map(f => (
          <div key={f.label}>
            <dt className="text-xs text-muted-foreground">{f.label}</dt>
            <dd className="mt-0.5 font-semibold">{f.value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  )
}

type SortKey = "change_pct" | "month" | "volume_ratio" | "rsi" | "from_high_pct"
type Sort = { key: SortKey; descending: boolean } | null
const sortValue = (r: ScanRow, key: SortKey) => (key === "month" ? r.returns["1mo"] : r[key])

function sorted(rows: ScanRow[], sort: Sort) {
  if (!sort) return rows
  return [...rows].sort((a, b) => {
    const x = sortValue(a, sort.key)
    const y = sortValue(b, sort.key)
    if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1 // unknown values stay last
    return sort.descending ? y - x : x - y
  })
}

function SortHead({ label, name, sort, onSort, className }: { label: string; name: SortKey; sort: Sort; onSort: (s: Sort) => void; className?: string }) {
  const active = sort?.key === name
  return (
    <th className={cn("num", className)} aria-sort={active ? (sort.descending ? "descending" : "ascending") : "none"}>
      <button
        type="button"
        className={cn("inline-flex items-center gap-1 hover:text-foreground", active && "text-foreground")}
        onClick={() => onSort(!active ? { key: name, descending: true } : sort.descending ? { key: name, descending: false } : null)}
      >
        {label}
        {active ? (
          <ChevronDown className={cn("h-3 w-3", !sort.descending && "rotate-180")} aria-hidden />
        ) : (
          <ChevronsUpDown className="h-3 w-3 opacity-50" aria-hidden />
        )}
      </button>
    </th>
  )
}

const SOON_DAYS = 14
const isSoon = (day: string) => new Date(day).getTime() - Date.now() < SOON_DAYS * 86_400_000

function Results({ rows, asOf, nifty, eventsKnown }: { rows: ScanRow[]; asOf: string | null; nifty: number | null; eventsKnown: boolean }) {
  const [open, setOpen] = useState<string | null>(null)
  const [sort, setSort] = useState<Sort>(null)
  const head = { sort, onSort: setSort }
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th>Stock</th>
            <SortHead label="Close" name="change_pct" {...head} />
            <SortHead label="1 month" name="month" className="hidden md:table-cell" {...head} />
            <SortHead label="Volume" name="volume_ratio" className="hidden sm:table-cell" {...head} />
            <SortHead label="RSI 14" name="rsi" className="hidden md:table-cell" {...head} />
            <SortHead label="From 52-week high" name="from_high_pct" className="hidden lg:table-cell" {...head} />
            <th className="hidden sm:table-cell">Pattern</th>
            <th>
              <span className="sr-only">Details</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {sorted(rows, sort).map(r => {
            const expanded = open === r.symbol
            return (
              <Fragment key={r.symbol}>
                <tr className="align-top hover:bg-accent/40">
                  <td>
                    <Link href={stockHref(r.symbol)} className="font-medium hover:underline">
                      {r.symbol}
                    </Link>
                    {r.name && r.name !== r.symbol && <span className="block max-w-[11rem] truncate text-xs text-muted-foreground">{r.name}</span>}
                    <span className="mt-1.5 block sm:hidden">
                      <Patterns row={r} asOf={asOf} />
                    </span>
                  </td>
                  <td className="num">
                    {formatPrice(r.price)}
                    <Change value={r.change_pct} className="flex justify-end text-xs" />
                  </td>
                  <td className="num hidden md:table-cell">
                    <Change value={r.returns["1mo"]} />
                  </td>
                  <td className="num hidden sm:table-cell">{usualTimes(r.volume_ratio)}</td>
                  <td className="num hidden md:table-cell">{r.rsi == null ? DASH : r.rsi.toFixed(1)}</td>
                  <td className="num hidden lg:table-cell">{formatPct(r.from_high_pct)}</td>
                  <td className="hidden sm:table-cell">
                    <Patterns row={r} asOf={asOf} />
                  </td>
                  <td className="text-right">
                    <button
                      type="button"
                      aria-expanded={expanded}
                      aria-label={`Details for ${r.symbol}`}
                      onClick={() => setOpen(expanded ? null : r.symbol)}
                      className="inline-flex h-8 items-center gap-1 rounded px-2 text-xs text-primary hover:bg-accent"
                    >
                      Details <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", expanded && "rotate-180")} aria-hidden />
                    </button>
                  </td>
                </tr>
                {expanded && (
                  <tr>
                    <td colSpan={8} className="bg-muted/40">
                      <Details row={r} nifty={nifty} eventsKnown={eventsKnown} />
                    </td>
                  </tr>
                )}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

const usualTimes = (ratio: number | null) => (ratio == null ? DASH : `${ratio.toFixed(1)}× usual`)

/** The patterns of one stock, how strong their past evidence is, and a company date that is close. */
function Patterns({ row, asOf }: { row: ScanRow; asOf: string | null }) {
  const event = row.next_event && isSoon(row.next_event.date) ? row.next_event : null
  return (
    <span className="block space-y-1.5">
      {row.signals.map(s => (
        <span key={s.key} className="block">
          <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
            {s.type}
            <Direction signal={s} />
            {!row.confirmed && <Provisional />}
          </span>
          {reading(s) && <span className="block text-xs text-muted-foreground">Past cases: {reading(s)}</span>}
        </span>
      ))}
      {!row.signals.length && !event && <span className="text-muted-foreground">None</span>}
      {event && (
        <span className="flex items-start gap-1.5 text-xs text-muted-foreground">
          <CalendarDays className="mt-px h-3.5 w-3.5 shrink-0" aria-hidden />
          <span>
            {formatDay(event.date)}: {event.title}
          </span>
        </span>
      )}
      {asOf && row.as_of !== asOf && <span className="block text-xs text-warn">Last bar {formatDay(row.as_of)}</span>}
    </span>
  )
}

function against(pct: number | null, name: string) {
  if (pct == null) return `${name}: not enough history`
  return pct === 0 ? `At the ${name}` : `${Math.abs(pct).toFixed(1)}% ${pct > 0 ? "above" : "below"} the ${name}`
}

function Details({ row, nifty, eventsKnown }: { row: ScanRow; nifty: number | null; eventsKnown: boolean }) {
  return (
    <div className="grid gap-x-8 gap-y-5 py-2 xl:grid-cols-[minmax(0,1fr)_19rem]">
      <div className="min-w-0 space-y-4">
        {row.signals.map(s => (
          <div key={s.key} className="space-y-1.5">
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="font-medium">{s.type}</span>
              <Direction signal={s} />
              <span className="text-xs text-muted-foreground">{s.detail}</span>
            </p>
            {s.meaning && <p className="max-w-[70ch]">{s.meaning}</p>}
            <Evidence signal={s} />
          </div>
        ))}
        {!row.signals.length && <p className="text-muted-foreground">No pattern on the latest bar. That is the normal state for most stocks on most days.</p>}
        <div className="flex flex-wrap gap-2">
          <Button asChild size="sm" variant="outline">
            <Link href={stockHref(row.symbol)}>Chart and why it moved</Link>
          </Button>
          <Button asChild size="sm" variant="outline">
            <Link href={`/price-alerts?stock=${encodeURIComponent(row.symbol)}`}>Set alert</Link>
          </Button>
        </div>
      </div>
      <dl className="space-y-2.5">
        <Fact label="Trend">
          {against(row.from_sma50_pct, "50-day average")}
          <br />
          {against(row.from_sma200_pct, "200-day average")}
        </Fact>
        <Fact label="52-week range">
          <RangeBar label="52-week range" low={row.low_52w} high={row.high_52w} value={row.price} />
        </Fact>
        <Fact label="Previous 20 sessions">
          {formatPrice(row.low_20d)} to {formatPrice(row.high_20d)}
        </Fact>
        <Fact label="1 month">
          {formatPct(row.returns["1mo"])}
          {nifty != null && <span className="text-muted-foreground"> (Nifty 50 {formatPct(nifty)})</span>}
        </Fact>
        <Fact label="3 months">{formatPct(row.returns["3mo"])}</Fact>
        <Fact label="1 year">{formatPct(row.returns["1y"])}</Fact>
        <Fact label="Usual daily range">{row.usual_range_pct == null ? DASH : `${row.usual_range_pct.toFixed(1)}% of the price`}</Fact>
        <Fact label="Volume">
          {usualTimes(row.volume_ratio)}
          {!row.confirmed && <span className="text-warn"> (session still running)</span>}
        </Fact>
        <Fact label="RSI 14">{row.rsi == null ? DASH : row.rsi.toFixed(1)}</Fact>
        <Fact label="Next company date">
          {row.next_event ? `${formatDay(row.next_event.date)}: ${row.next_event.title}` : eventsKnown ? "None announced for the next 60 days" : "Not known, the calendar did not answer"}
        </Fact>
      </dl>
    </div>
  )
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4">
      <dt className="shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-right">{children}</dd>
    </div>
  )
}
