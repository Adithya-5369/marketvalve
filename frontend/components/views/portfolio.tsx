"use client"

import { useId, useState, type FormEvent } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { ArrowDown, ArrowUp, Pencil, RefreshCw, Trash2 } from "lucide-react"
import { toast } from "sonner"
import { cn } from "@/lib/utils"
import { directionClass, formatDay, formatMoney, formatPct, formatPrice, formatQty, formatSignedMoney } from "@/lib/format"
import { cleanSymbol, stockHref, useApi } from "@/lib/market"
import {
  totalsOf,
  useValuedFunds,
  useValuedStocks,
  type FundHolding,
  type PortfolioTotals,
  type StockHolding,
  type ValuedHolding,
} from "@/lib/user-data"
import { useDebounced } from "@/lib/use-debounced"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Change, EmptyState, FreshnessTag, PageHeader, Panel, RowsSkeleton, Segmented } from "@/components/panel"
import { ImportHoldings } from "@/components/import-holdings"
import { PortfolioCheckTab } from "@/components/portfolio-check"
import { SymbolInput } from "@/components/symbol-input"

export type PortfolioTab = "stocks" | "funds" | "check"

export function PortfolioView({ tab }: { tab: PortfolioTab }) {
  const router = useRouter()
  const stocks = useValuedStocks()
  const funds = useValuedFunds()
  const totals = totalsOf([...stocks.rows, ...funds.rows])
  const ready = stocks.ready && funds.ready
  const count = stocks.rows.length + funds.rows.length

  function refresh() {
    stocks.refresh()
    funds.refresh()
  }

  return (
    <>
      <PageHeader
        title="Portfolio"
        actions={
          <Button variant="outline" size="sm" disabled={!count || stocks.refreshing || funds.refreshing} onClick={refresh}>
            <RefreshCw className={stocks.refreshing || funds.refreshing ? "animate-spin" : ""} /> Refresh prices
          </Button>
        }
      />
      <div className="space-y-4">
        {(count > 0 || !ready) && (
          <Totals totals={totals} today={totalsOf(stocks.rows)} loading={!ready || (totals.value == null && (stocks.pricing || funds.pricing))} />
        )}
        <Segmented<PortfolioTab>
          label="Portfolio section"
          value={tab}
          onChange={t => router.replace(t === "stocks" ? "/portfolio" : `/portfolio?tab=${t}`, { scroll: false })}
          options={[
            { value: "stocks", label: `Stocks (${stocks.rows.length})` },
            { value: "funds", label: `Mutual funds (${funds.rows.length})` },
            { value: "check", label: "Check" },
          ]}
        />
        {tab === "stocks" && <StocksTab data={stocks} />}
        {tab === "funds" && <FundsTab data={funds} />}
        {tab === "check" && <PortfolioCheckTab />}
      </div>
    </>
  )
}

function Totals({ totals, today, loading }: { totals: PortfolioTotals; today: PortfolioTotals; loading: boolean }) {
  const items = [
    { label: "Current value", value: formatMoney(totals.value) },
    { label: "Invested", value: formatMoney(totals.invested) },
    { label: "Total return", value: formatSignedMoney(totals.pnl), pct: totals.pnlPct, tone: totals.pnl },
    { label: "Stocks today", value: formatSignedMoney(today.dayChange), pct: today.dayChangePct, tone: today.dayChange },
  ]
  return (
    <Panel flush>
      <dl className="grid grid-cols-2 lg:grid-cols-4">
        {items.map((item, i) => (
          <div key={item.label} className={cn("px-4 py-3.5", i % 2 === 1 && "border-l", i > 1 && "border-t lg:border-t-0", i === 2 && "lg:border-l")}>
            <dt className="text-xs text-muted-foreground">{item.label}</dt>
            <dd className={cn("mt-1 text-lg font-semibold tracking-tight", item.tone !== undefined && directionClass(item.tone))}>
              {loading ? <Skeleton className="h-7 w-28" /> : item.value}
              {!loading && item.pct != null && <span className="ml-2 text-sm font-normal">{formatPct(item.pct)}</span>}
            </dd>
          </div>
        ))}
      </dl>
      {!loading && totals.unpriced > 0 && (
        <p className="border-t px-4 py-2 text-xs text-warn">
          {totals.unpriced} holding{totals.unpriced > 1 ? "s have" : " has"} no current price. Value and return leave {totals.unpriced > 1 ? "them" : "it"} out.
        </p>
      )}
    </Panel>
  )
}

/** Combines a repeat purchase into one row with the weighted average price. */
const averaged = (qtyA: number, priceA: number, qtyB: number, priceB: number) =>
  qtyA + qtyB > 0 ? Math.round(((qtyA * priceA + qtyB * priceB) / (qtyA + qtyB)) * 10_000) / 10_000 : 0

function StocksTab({ data }: { data: ReturnType<typeof useValuedStocks> }) {
  const { rows, ready, synced, pricing, update } = data
  const [symbol, setSymbol] = useState("")
  const priced = rows.find(r => r.freshness)

  function add(qty: number, price: number) {
    const s = cleanSymbol(symbol)
    update(all => {
      const i = all.findIndex(h => h.symbol === s)
      if (i < 0) return [...all, { symbol: s, qty, avg_price: price }]
      return all.map((h, n) => (n === i ? { ...h, qty: h.qty + qty, avg_price: averaged(h.qty, h.avg_price, qty, price) } : h))
    })
    toast(rows.some(r => r.id === s) ? `Added to your ${s} holding and averaged the price` : `Added ${s}`)
    setSymbol("")
  }

  return (
    <>
      <Panel title="Add a stock" aside={<ImportHoldings />}>
        <AddForm unit="Quantity" canAdd={!!symbol.trim()} onAdd={add}>
          {id => <SymbolInput id={id} value={symbol} onChange={setSymbol} onSelect={setSymbol} />}
        </AddForm>
      </Panel>
      <Holdings<StockHolding>
        rows={rows}
        ready={ready}
        synced={synced}
        pricing={pricing}
        unit="Quantity"
        lastColumn={{ label: "Today", value: r => r.dayChangePct }}
        aside={priced && <FreshnessTag freshness={priced.freshness} />}
        empty="Add your first stock above, or import the holdings file from your broker. Prices update on their own while the market is open."
        nameOf={r => (
          <Link href={stockHref(r.id)} className="font-medium hover:underline">
            {r.name}
          </Link>
        )}
        update={update}
        edit={(h, qty, avg_price) => ({ ...h, qty, avg_price })}
      />
    </>
  )
}

type FundMatch = { schemeCode: number; schemeName: string }

function FundsTab({ data }: { data: ReturnType<typeof useValuedFunds> }) {
  const { rows, ready, synced, pricing, update } = data
  const [query, setQuery] = useState("")
  const [fund, setFund] = useState<FundMatch | null>(null)
  const text = useDebounced(query.trim(), 300)
  const { data: matches, isLoading, error } = useApi<FundMatch[]>(!fund && text.length > 2 ? `/mf/search?q=${encodeURIComponent(text)}` : null)
  const oneYear = new Map(rows.map(r => [r.id, r.returns?.["1Y"] ?? null]))
  const navDate = rows.find(r => r.priceDate)?.priceDate

  function add(units: number, price: number) {
    if (!fund) return
    const code = String(fund.schemeCode)
    update(all => {
      const i = all.findIndex(m => m.scheme_code === code)
      if (i < 0) return [...all, { scheme_code: code, scheme_name: fund.schemeName, units, avg_price: price }]
      return all.map((m, n) => (n === i ? { ...m, units: m.units + units, avg_price: averaged(m.units, m.avg_price, units, price) } : m))
    })
    toast(`Added ${fund.schemeName}`)
    setFund(null)
    setQuery("")
  }

  return (
    <>
      <Panel title="Add a mutual fund">
        <AddForm unit="Units" priceLabel="Average NAV" canAdd={!!fund} onAdd={add}>
          {id => (
            <Input
              id={id}
              value={fund ? fund.schemeName : query}
              placeholder="Search by fund name"
              autoComplete="off"
              onChange={e => {
                setFund(null)
                setQuery(e.target.value)
              }}
            />
          )}
        </AddForm>
        {!fund && text.length > 2 && (
          <div className="mt-3 max-h-64 overflow-y-auto rounded-md border">
            {isLoading ? (
              <RowsSkeleton rows={3} />
            ) : error ? (
              <p className="px-3 py-3 text-sm text-destructive">{error.message}</p>
            ) : !matches?.length ? (
              <p className="px-3 py-3 text-sm text-muted-foreground">No fund matches “{text}”. Try the fund house and one more word.</p>
            ) : (
              <ul className="divide-y">
                {matches.slice(0, 20).map(m => (
                  <li key={m.schemeCode}>
                    <button type="button" className="w-full px-3 py-2.5 text-left text-sm hover:bg-accent" onClick={() => setFund(m)}>
                      {m.schemeName}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </Panel>
      <Holdings<FundHolding>
        rows={rows}
        ready={ready}
        synced={synced}
        pricing={pricing}
        unit="Units"
        lastColumn={{ label: "Fund, 1 year", value: r => oneYear.get(r.id) ?? null }}
        aside={navDate && `NAV of ${navDate}, from AMFI`}
        empty="Search for a fund above and enter your units and average NAV."
        nameOf={r => <span className="block max-w-[34ch] font-medium leading-snug">{r.name}</span>}
        update={update}
        edit={(m, units, avg_price) => ({ ...m, units, avg_price })}
      />
    </>
  )
}

const toNumber = (text: string) => Number(text.replace(/[,₹\s]/g, ""))

function AddForm({
  unit,
  priceLabel = "Average price",
  canAdd,
  onAdd,
  children,
}: {
  unit: string
  priceLabel?: string
  canAdd: boolean
  onAdd: (qty: number, price: number) => void
  children: (id: string) => React.ReactNode
}) {
  const id = useId()
  const [qty, setQty] = useState("")
  const [price, setPrice] = useState("")
  const [error, setError] = useState("")

  function submit(e: FormEvent) {
    e.preventDefault()
    const q = toNumber(qty)
    const p = toNumber(price)
    if (!canAdd) return setError("Choose what you own from the list first.")
    if (!(q > 0)) return setError(`Enter the ${unit.toLowerCase()} as a number above 0.`)
    if (!(p > 0)) return setError("Enter the average price you paid, above 0.")
    onAdd(q, p)
    setQty("")
    setPrice("")
    setError("")
  }

  return (
    <form onSubmit={submit}>
      <div className="grid items-end gap-3 sm:grid-cols-[minmax(0,1fr)_8rem_9rem_auto]">
        <Field id={`${id}-name`} label="Name">
          {children(`${id}-name`)}
        </Field>
        <Field id={`${id}-qty`} label={unit}>
          <Input id={`${id}-qty`} inputMode="decimal" value={qty} onChange={e => setQty(e.target.value)} />
        </Field>
        <Field id={`${id}-price`} label={`${priceLabel} (₹)`}>
          <Input id={`${id}-price`} inputMode="decimal" value={price} onChange={e => setPrice(e.target.value)} />
        </Field>
        <Button type="submit">Add</Button>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {error}
        </p>
      )}
    </form>
  )
}

function Field({ id, label, children }: { id: string; label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 space-y-1.5">
      <label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </label>
      {children}
    </div>
  )
}

type SortKey = "name" | "value" | "pnlPct" | "last"
type HoldingsProps<T> = {
  rows: ValuedHolding[]
  ready: boolean
  synced: boolean
  pricing: boolean
  unit: string
  lastColumn: { label: string; value: (r: ValuedHolding) => number | null }
  aside?: React.ReactNode
  empty: string
  nameOf: (r: ValuedHolding) => React.ReactNode
  update: (change: (items: T[]) => T[]) => void
  edit: (item: T, qty: number, avgPrice: number) => T
}

function Holdings<T>({ rows, ready, synced, pricing, unit, lastColumn, aside, empty, nameOf, update, edit }: HoldingsProps<T>) {
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "value", desc: true })
  const [editing, setEditing] = useState<number | null>(null)
  const total = totalsOf(rows).value

  if (!ready) {
    return (
      <Panel flush>
        <RowsSkeleton />
      </Panel>
    )
  }
  if (!rows.length) {
    return (
      <Panel flush>
        <EmptyState title="Nothing here yet">{empty}</EmptyState>
      </Panel>
    )
  }

  // `index` is the position in the saved list, which edits and removals refer to.
  const ordered = rows.map((row, index) => ({ row, index }))
  const sortValue = (r: ValuedHolding) => (sort.key === "last" ? lastColumn.value(r) : sort.key === "value" ? r.value ?? r.invested : r.pnlPct)
  ordered.sort((a, b) => {
    const order = sort.key === "name" ? a.row.name.localeCompare(b.row.name) : (sortValue(a.row) ?? -Infinity) - (sortValue(b.row) ?? -Infinity)
    return (sort.desc ? -1 : 1) * (order || 0)
  })

  function remove(index: number) {
    let removed: T | undefined
    update(all => {
      removed = all[index]
      return all.filter((_, i) => i !== index)
    })
    toast(`Removed ${rows[index].name}`, {
      action: { label: "Undo", onClick: () => update(all => (removed ? [...all.slice(0, index), removed, ...all.slice(index)] : all)) },
    })
  }

  const head = (key: SortKey, label: string, numeric = true, className = "") => (
    <th className={cn(numeric && "num", className)} aria-sort={sort.key === key ? (sort.desc ? "descending" : "ascending") : undefined}>
      <button
        type="button"
        className="inline-flex items-center gap-1 hover:text-foreground"
        onClick={() => setSort(s => ({ key, desc: s.key === key ? !s.desc : key !== "name" }))}
      >
        {label}
        {sort.key === key && (sort.desc ? <ArrowDown className="h-3 w-3" /> : <ArrowUp className="h-3 w-3" />)}
      </button>
    </th>
  )

  return (
    <Panel title="Holdings" flush aside={aside}>
      <div className="table-scroll pt-1">
        <table className="data-table sm:min-w-[52rem]">
          <thead>
            <tr>
              {head("name", "Name", false)}
              <th className="num max-sm:hidden">{unit}</th>
              <th className="num max-sm:hidden">Average</th>
              <th className="num max-sm:hidden">Price</th>
              {head("last", lastColumn.label, true, "max-sm:hidden")}
              {head("value", "Value")}
              {head("pnlPct", "Return")}
              <th className="num max-sm:hidden">Share of total</th>
              <th>
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {ordered.map(({ row: r, index }) => (
              <tr key={`${r.id}-${index}`} className="hover:bg-accent/40">
                <td>
                  {nameOf(r)}
                  <span className="mt-0.5 block text-xs text-muted-foreground sm:hidden">
                    {formatQty(r.qty)} at {formatPrice(r.avgPrice)}
                    {r.price == null && !pricing && <span className="block text-warn">Price unavailable</span>}
                  </span>
                </td>
                <td className="num max-sm:hidden">{formatQty(r.qty)}</td>
                <td className="num max-sm:hidden">{formatPrice(r.avgPrice)}</td>
                <td className="num max-sm:hidden" title={r.priceDate ? `As of ${formatDay(r.priceDate)}` : undefined}>
                  {r.price != null ? formatPrice(r.price) : pricing ? <Skeleton className="ml-auto h-4 w-16" /> : <span className="text-xs text-warn">Price unavailable</span>}
                </td>
                <td className="num max-sm:hidden">
                  <Change value={lastColumn.value(r)} />
                </td>
                <td className="num font-medium">{formatMoney(r.value)}</td>
                <td className={cn("num", directionClass(r.pnl))}>
                  {formatSignedMoney(r.pnl)}
                  <span className="block text-xs">{formatPct(r.pnlPct)}</span>
                </td>
                <td className="num max-sm:hidden">
                  {r.value != null && total ? (
                    <span className="inline-flex items-center gap-2">
                      <span aria-hidden className="h-1 w-14 overflow-hidden rounded-full bg-muted">
                        <span className="block h-full rounded-full bg-primary" style={{ width: `${(r.value / total) * 100}%` }} />
                      </span>
                      <span className="w-11">{((r.value / total) * 100).toFixed(1)}%</span>
                    </span>
                  ) : (
                    "–"
                  )}
                </td>
                <td className="whitespace-nowrap text-right">
                  <Button variant="ghost" size="icon" className="h-8 w-8 text-muted-foreground" disabled={!synced} aria-label={`Edit ${r.name}`} onClick={() => setEditing(index)}>
                    <Pencil />
                  </Button>
                  <Button variant="ghost" size="icon" className="h-8 w-8 text-muted-foreground hover:text-destructive" disabled={!synced} aria-label={`Remove ${r.name}`} onClick={() => remove(index)}>
                    <Trash2 />
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing !== null && rows[editing] && (
        <EditDialog
          row={rows[editing]}
          unit={unit}
          onClose={() => setEditing(null)}
          onSave={(qty, price) => {
            update(all => all.map((item, i) => (i === editing ? edit(item, qty, price) : item)))
            setEditing(null)
          }}
        />
      )}
    </Panel>
  )
}

function EditDialog({ row, unit, onClose, onSave }: { row: ValuedHolding; unit: string; onClose: () => void; onSave: (qty: number, price: number) => void }) {
  const [qty, setQty] = useState(String(row.qty))
  const [price, setPrice] = useState(String(row.avgPrice))
  const valid = toNumber(qty) > 0 && toNumber(price) >= 0
  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent aria-describedby={undefined} className="max-w-sm">
        <DialogTitle className="pr-6 text-base leading-snug">{row.name}</DialogTitle>
        <form
          className="space-y-4"
          onSubmit={e => {
            e.preventDefault()
            if (valid) onSave(toNumber(qty), toNumber(price))
          }}
        >
          <Field id="edit-qty" label={unit}>
            <Input id="edit-qty" inputMode="decimal" value={qty} onChange={e => setQty(e.target.value)} />
          </Field>
          <Field id="edit-price" label="Average price (₹)">
            <Input id="edit-price" inputMode="decimal" value={price} onChange={e => setPrice(e.target.value)} />
          </Field>
          <Button type="submit" className="w-full" disabled={!valid}>
            Save changes
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
