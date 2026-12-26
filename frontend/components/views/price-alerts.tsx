"use client"

import { useEffect, useState, type FormEvent } from "react"
import Link from "next/link"
import { Trash2 } from "lucide-react"
import { toast } from "sonner"
import { formatPct, formatPrice, timeAgo } from "@/lib/format"
import { cleanSymbol, stockHref, useQuotes } from "@/lib/market"
import { usePriceAlerts, type PriceAlert } from "@/lib/user-data"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { EmptyState, PageHeader, Panel, RowsSkeleton, Segmented } from "@/components/panel"
import { SymbolInput } from "@/components/symbol-input"

export function PriceAlertsView({ stock }: { stock?: string }) {
  const { items, ready, update } = usePriceAlerts()
  const [symbol, setSymbol] = useState(stock ? cleanSymbol(stock) : "")
  const [chosen, setChosen] = useState(symbol)
  const [condition, setCondition] = useState<PriceAlert["condition"]>("above")
  const [target, setTarget] = useState("")
  const [error, setError] = useState("")
  const { quotes } = useQuotes(chosen ? [...items.map(a => a.symbol), chosen] : items.map(a => a.symbol))
  const current = chosen ? quotes[chosen]?.last_price ?? null : null

  function add(e: FormEvent) {
    e.preventDefault()
    const s = cleanSymbol(symbol)
    const price = Number(target.replace(/[,₹\s]/g, ""))
    if (!s) return setError("Choose a stock first.")
    if (!(price > 0)) return setError("Enter a target price above 0.")
    if (current != null && s === chosen && (condition === "above" ? current >= price : current <= price)) {
      return setError(`${s} is already ${condition} that price (${formatPrice(current)}). Choose another target.`)
    }
    update(all => [...all, { id: crypto.randomUUID(), symbol: s, condition, target: price, createdAt: new Date().toISOString() }])
    toast(`Alert set: ${s} ${condition} ${formatPrice(price)}`)
    setTarget("")
    setError("")
  }

  function remove(alert: PriceAlert) {
    update(all => all.filter(a => a.id !== alert.id))
    toast("Alert removed", { action: { label: "Undo", onClick: () => update(all => [...all, alert]) } })
  }

  const waiting = items.filter(a => !a.triggered)
  const reached = items.filter(a => a.triggered)

  return (
    <>
      <PageHeader title="Price alerts">
        MarketValve checks your alerts every minute during market hours while it is open in a tab. It cannot reach you when it is closed.
      </PageHeader>
      <div className="space-y-4">
        <Panel title="New alert" aside={<NotificationSwitch />}>
          <form onSubmit={add} className="flex flex-wrap items-end gap-3">
            <div className="min-w-0 flex-1 basis-56 space-y-1.5">
              <label htmlFor="alert-symbol" className="text-xs text-muted-foreground">
                Stock {current != null && <span className="text-foreground">now {formatPrice(current)}</span>}
              </label>
              <SymbolInput id="alert-symbol" value={symbol} onChange={setSymbol} onSelect={s => { setSymbol(s); setChosen(s) }} />
            </div>
            <Segmented
              label="Condition"
              className="mb-1"
              value={condition}
              onChange={setCondition}
              options={[
                { value: "above", label: "Rises above" },
                { value: "below", label: "Falls below" },
              ]}
            />
            <div className="w-36 space-y-1.5">
              <label htmlFor="alert-target" className="text-xs text-muted-foreground">
                Target price (₹)
              </label>
              <Input id="alert-target" inputMode="decimal" value={target} onChange={e => setTarget(e.target.value)} />
            </div>
            <Button type="submit">Set alert</Button>
          </form>
          {error && (
            <p role="alert" className="mt-2 text-sm text-destructive">
              {error}
            </p>
          )}
        </Panel>

        <Panel title="Waiting" flush>
          {!ready ? (
            <RowsSkeleton rows={3} />
          ) : !waiting.length ? (
            <EmptyState title="No alerts waiting">Set a target above and it will be checked on every page.</EmptyState>
          ) : (
            <AlertList alerts={waiting} onRemove={remove}>
              {a => {
                const price = quotes[a.symbol]?.last_price
                return price == null ? (
                  <span className="text-warn">Price unavailable</span>
                ) : (
                  <>
                    Now {formatPrice(price)}, needs {formatPct(((a.target - price) / price) * 100)}
                  </>
                )
              }}
            </AlertList>
          )}
        </Panel>

        {reached.length > 0 && (
          <Panel title="Reached" flush>
            <AlertList
              alerts={reached}
              onRemove={remove}
              // A new id, because the old one is remembered as already reported.
              onRepeat={a => update(all => all.map(x => (x.id === a.id ? { ...x, id: crypto.randomUUID(), triggered: false, triggeredAt: undefined } : x)))}
            >
              {a => (a.triggeredAt ? `Reached ${timeAgo(a.triggeredAt)}` : "Reached")}
            </AlertList>
          </Panel>
        )}
      </div>
    </>
  )
}

function AlertList({
  alerts,
  onRemove,
  onRepeat,
  children,
}: {
  alerts: PriceAlert[]
  onRemove: (a: PriceAlert) => void
  onRepeat?: (a: PriceAlert) => void
  children: (a: PriceAlert) => React.ReactNode
}) {
  return (
    <ul className="divide-y pt-1">
      {alerts.map(a => (
        <li key={a.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 text-sm">
          <span className="min-w-0 flex-1 basis-52">
            <Link href={stockHref(a.symbol)} className="font-medium hover:underline">
              {a.symbol}
            </Link>{" "}
            {a.condition} {formatPrice(a.target)}
          </span>
          <span className="text-muted-foreground">{children(a)}</span>
          {onRepeat && (
            <Button variant="outline" size="sm" className="h-8" onClick={() => onRepeat(a)}>
              Watch again
            </Button>
          )}
          <Button variant="ghost" size="icon" className="h-8 w-8 text-muted-foreground hover:text-destructive" aria-label={`Remove the ${a.symbol} alert`} onClick={() => onRemove(a)}>
            <Trash2 />
          </Button>
        </li>
      ))}
    </ul>
  )
}

/** Browser notifications also show while another tab is in front. */
function NotificationSwitch() {
  const [permission, setPermission] = useState<NotificationPermission | "unsupported" | null>(null)
  useEffect(() => setPermission(typeof Notification === "undefined" ? "unsupported" : Notification.permission), [])
  if (permission === "granted") return <span>Browser notifications are on</span>
  if (permission === "denied") return <span>Browser notifications are blocked in your browser settings</span>
  if (permission !== "default") return null
  return (
    <button type="button" className="text-primary hover:underline" onClick={async () => setPermission(await Notification.requestPermission())}>
      Turn on browser notifications
    </button>
  )
}
