"use client"

import { useEffect, useRef } from "react"
import { useRouter } from "next/navigation"
import { toast } from "sonner"
import { formatPrice } from "@/lib/format"
import { stockHref, useQuotes } from "@/lib/market"
import { usePriceAlerts, type PriceAlert } from "@/lib/user-data"

const reached = (a: PriceAlert, price: number) => (a.condition === "above" ? price >= a.target : price <= a.target)

/** Checks waiting price alerts on every page while the app is open, and reports each one once. */
export function AlertWatcher() {
  const router = useRouter()
  const { items, update } = usePriceAlerts()
  const waiting = items.filter(a => !a.triggered)
  const { quotes } = useQuotes(waiting.map(a => a.symbol))
  const reported = useRef(new Set<string>())

  useEffect(() => {
    const hits = waiting.filter(a => {
      const q = quotes[a.symbol]
      return q?.last_price != null && q.freshness !== "stale" && reached(a, q.last_price) && !reported.current.has(a.id)
    })
    if (!hits.length) return
    for (const a of hits) {
      reported.current.add(a.id)
      const title = `${a.symbol} is ${a.condition} ${formatPrice(a.target)}`
      const body = `Last price ${formatPrice(quotes[a.symbol].last_price)}`
      toast(title, { description: body, duration: 20_000, action: { label: "Open", onClick: () => router.push(stockHref(a.symbol)) } })
      if (typeof Notification !== "undefined" && Notification.permission === "granted") {
        try {
          new Notification(title, { body, tag: a.id })
        } catch {
          // Some mobile browsers only allow notifications from a service worker; the toast still shows.
        }
      }
    }
    const ids = new Set(hits.map(a => a.id))
    const triggeredAt = new Date().toISOString()
    update(all => all.map(a => (ids.has(a.id) ? { ...a, triggered: true, triggeredAt } : a)))
    // Runs when prices or alerts change; the rest is derived from them.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [quotes, items])

  return null
}
