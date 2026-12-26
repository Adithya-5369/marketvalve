"use client"

import useSWR from "swr"
import { toast } from "sonner"
import { useAuth } from "@/components/auth-provider"
import { loadUserData, saveUserData } from "./firestore"
import { apiJson } from "./api"
import { useQuotes, type Freshness } from "./market"

export type StockHolding = { symbol: string; qty: number; avg_price: number }
export type FundHolding = { scheme_code: string; scheme_name: string; units: number; avg_price: number }
export type PriceAlert = {
  id: string
  symbol: string
  condition: "above" | "below"
  target: number
  createdAt: string
  /** Set by the alert watcher the first time the target is reached. */
  triggered?: boolean
  triggeredAt?: string
}

/**
 * One list stored under users/{uid}/data/{name}. The local copy shows at once,
 * then Firestore replaces it. `update` applies a change to the Firestore copy,
 * loading it first if needed, so an old local copy cannot overwrite newer data.
 * `synced` turns true with that copy; edits by position must wait for it.
 */
export function useUserList<T>(name: string, normalize: (rows: any[]) => T[] = rows => rows) {
  const { user } = useAuth()
  const uid = user?.uid
  const load = async () => normalize((await loadUserData(uid!, name)) || [])
  const { data, mutate } = useSWR<T[]>(uid ? ["user-list", uid, name] : null, load, {
    revalidateOnFocus: false,
    revalidateIfStale: false,
    dedupingInterval: 5_000,
  })

  const local = data === undefined && uid ? readLocal(uid, name) : null
  const items = data ?? (local ? normalize(local) : [])

  async function update(change: (items: T[]) => T[]) {
    if (!uid) return
    let next: T[] | undefined
    try {
      // The callback receives the newest cached list, not the one from this render.
      next = await mutate(async current => change(current ?? (await load())), { revalidate: false })
    } catch {
      toast.error("Your saved data could not be loaded, so nothing was changed. Try again when you are online.")
      return
    }
    if (next && !(await saveUserData(uid, name, next))) {
      toast.warning("Saved on this device only. It could not reach your account; check your connection.")
    }
  }

  return { items, ready: data !== undefined || local !== null, synced: data !== undefined, update }
}

function readLocal(uid: string, name: string): any[] | null {
  try {
    const rows = JSON.parse(localStorage.getItem(`mv_${uid}_${name}`) || "null")
    return Array.isArray(rows) ? rows : null
  } catch {
    return null
  }
}

const toStock = (h: any): StockHolding => ({
  symbol: String(h.symbol || ""),
  qty: Number(h.qty) || 0,
  avg_price: Number(h.avg_price) || 0,
})

/** Older rows stored the total under `invested` instead of the price per unit. */
const toFund = (m: any): FundHolding => {
  const units = Number(m.units) || 0
  const avg = m.avg_price ?? (units > 0 ? Number(m.invested) / units : 0)
  return { scheme_code: String(m.scheme_code), scheme_name: String(m.scheme_name || ""), units, avg_price: Number(avg) || 0 }
}

export const useStockHoldings = () => useUserList("portfolio_stocks", rows => rows.map(toStock))
export const useFundHoldings = () => useUserList("portfolio_mf", rows => rows.map(toFund))
export const usePriceAlerts = () => useUserList<PriceAlert>("price_alerts")

/** Every stock the user owns or follows. `ready` once both lists are known. */
export function useOwnSymbols() {
  const holdings = useStockHoldings()
  const watchlist = useWatchlist()
  return {
    symbols: Array.from(new Set([...holdings.items.map(h => h.symbol), ...watchlist.items])),
    ready: holdings.ready && watchlist.ready,
  }
}

export function useWatchlist() {
  const list = useUserList<string>("watchlist")
  return {
    ...list,
    has: (symbol: string) => list.items.includes(symbol),
    add: (symbol: string) => list.update(all => (all.includes(symbol) ? all : [...all, symbol])),
    remove: (symbol: string) => list.update(all => all.filter(s => s !== symbol)),
  }
}

/** One holding with its current value. Unpriced holdings keep `null`, so the UI never shows a false 0% return. */
export type ValuedHolding = {
  id: string
  name: string
  qty: number
  avgPrice: number
  invested: number
  price: number | null
  value: number | null
  pnl: number | null
  pnlPct: number | null
  dayChange: number | null
  dayChangePct: number | null
  freshness: Freshness | null
  priceDate: string | null
}

export type PortfolioTotals = {
  invested: number
  value: number | null
  pnl: number | null
  pnlPct: number | null
  dayChange: number | null
  dayChangePct: number | null
  unpriced: number
}

function valueHolding(
  base: Pick<ValuedHolding, "id" | "name" | "qty" | "avgPrice">,
  price: number | null | undefined,
  previousClose: number | null | undefined,
  extra: Pick<ValuedHolding, "freshness" | "priceDate">,
): ValuedHolding {
  const invested = base.qty * base.avgPrice
  const value = price == null ? null : base.qty * price
  const pnl = value == null ? null : value - invested
  const perShare = price == null || previousClose == null ? null : price - previousClose
  return {
    ...base,
    ...extra,
    invested,
    price: price ?? null,
    value,
    pnl,
    pnlPct: pnl == null || invested <= 0 ? null : (pnl / invested) * 100,
    dayChange: perShare == null ? null : perShare * base.qty,
    dayChangePct: perShare == null || !previousClose ? null : (perShare / previousClose) * 100,
  }
}

/** Totals cover priced holdings only; `unpriced` says how many were left out. */
export function totalsOf(rows: ValuedHolding[]): PortfolioTotals {
  const priced = rows.filter(r => r.value != null)
  const withDay = priced.filter(r => r.dayChange != null)
  const sum = (list: ValuedHolding[], pick: (r: ValuedHolding) => number | null) =>
    list.reduce((total, r) => total + (pick(r) || 0), 0)
  const invested = sum(rows, r => r.invested)
  const pricedCost = sum(priced, r => r.invested)
  const value = priced.length ? sum(priced, r => r.value) : null
  const pnl = value == null ? null : value - pricedCost
  const dayChange = withDay.length ? sum(withDay, r => r.dayChange) : null
  const dayBase = sum(withDay, r => r.value) - (dayChange || 0)
  return {
    invested,
    value,
    pnl,
    pnlPct: pnl == null || pricedCost <= 0 ? null : (pnl / pricedCost) * 100,
    dayChange,
    dayChangePct: dayChange == null || dayBase <= 0 ? null : (dayChange / dayBase) * 100,
    unpriced: rows.length - priced.length,
  }
}

export function useValuedStocks() {
  const { items, ready, synced, update } = useStockHoldings()
  const { quotes, isLoading, isValidating, refresh, error } = useQuotes(items.map(h => h.symbol))
  const rows = items.map(h => {
    const q = quotes[h.symbol]
    return valueHolding(
      { id: h.symbol, name: h.symbol, qty: h.qty, avgPrice: h.avg_price },
      q?.last_price,
      q?.previous_close,
      { freshness: q?.freshness ?? null, priceDate: q?.session_date ?? null },
    )
  })
  return { rows, ready, pricing: isLoading, refreshing: isValidating, refresh, error, synced, update }
}

type FundNav = { status: string; current_nav?: number; nav_date?: string; scheme_category?: string; returns?: Record<string, number | null> }
export type ValuedFund = ValuedHolding & { returns: Record<string, number | null> | null }

export function useValuedFunds() {
  const { items, ready, synced, update } = useFundHoldings()
  const codes = Array.from(new Set(items.map(m => m.scheme_code))).sort()
  const { data, isLoading, isValidating, mutate } = useSWR<Record<string, FundNav>>(
    codes.length ? ["fund-navs", codes.join(",")] : null,
    async () => {
      const navs = await Promise.all(
        codes.map(code => apiJson<FundNav>(`/mf/nav/${encodeURIComponent(code)}`).catch(() => ({ status: "error" }))),
      )
      return Object.fromEntries(codes.map((code, i) => [code, navs[i]]))
    },
    { revalidateOnFocus: false, keepPreviousData: true, dedupingInterval: 5 * 60_000 },
  )
  const rows: ValuedFund[] = items.map(m => {
    const nav = data?.[m.scheme_code]
    const priced = nav?.status === "success"
    return {
      ...valueHolding(
        { id: m.scheme_code, name: m.scheme_name, qty: m.units, avgPrice: m.avg_price },
        priced ? nav.current_nav : null,
        null, // NAV is published once a day, so there is no intraday change
        { freshness: priced ? "end_of_day" : null, priceDate: priced ? nav.nav_date ?? null : null },
      ),
      returns: priced ? nav.returns ?? null : null,
    }
  })
  return { rows, ready, pricing: isLoading, refreshing: isValidating, refresh: () => mutate(), synced, update }
}
