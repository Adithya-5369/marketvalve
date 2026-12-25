"use client"

import useSWR, { type SWRConfiguration } from "swr"
import { apiJson } from "./api"

/** Market data hooks. Every value comes from the backend with its source and freshness. */

export type Freshness = "live" | "delayed" | "end_of_day" | "stale" | "unavailable"

export type Quote = {
  symbol: string
  last_price: number | null
  previous_close: number | null
  change: number | null
  change_pct: number | null
  open: number | null
  high: number | null
  low: number | null
  volume: number | null
  session_date: string | null
  source: string
  freshness: Freshness
}

export type IndexLevel = {
  key: string
  name: string
  last: number | null
  previous_close: number | null
  change: number | null
  change_pct: number | null
  freshness: Freshness
  source: string
  exchange_timestamp: string | null
}

export type IndexBoard = {
  headline: (IndexLevel & { line: number[] | null })[]
  sectors: IndexLevel[]
}

export type IndexRange = "1d" | "1mo" | "1y" | "5y"
export type IndexHistory = { key: string; range: IndexRange; intraday: boolean; times: number[]; dates: string[]; close: number[] }

export type StockRow = {
  symbol: string
  name: string
  last_price: number | null
  previous_close: number | null
  change_abs: number | null
  change_pct: number | null
  volume: number | null
  source: string
  freshness: Freshness
  stale: boolean
}

export type MarketStatus = { is_open: boolean; status: string; reason: string | null; trade_date: string | null }

export type NewsItem = {
  title: string
  desc: string
  link: string
  date: string
  source: string
  sentiment: "Bullish" | "Bearish" | "Neutral" | null
  type: string | null
  reason: string | null
}
export type News = { items: NewsItem[]; pending: boolean; sentiment_enabled: boolean }

export type ChartPeriod = "1d" | "5d" | "1mo" | "3mo" | "6mo" | "1y" | "2y" | "5y"
type Series = (number | null)[]
export type ChartData = {
  error?: string
  ticker: string
  intraday: boolean
  dates: string[]
  times?: number[]
  ohlc: { open: Series; high: Series; low: Series; close: Series }
  volume: Series
  source: string
  freshness: Freshness
  // Daily periods only.
  lastPrice?: number | null
  previousClose?: number | null
  lastCandleComplete?: boolean
  priceBasis?: string
  sma20?: Series
  sma50?: Series
  bb_upper?: Series
  bb_lower?: Series
  rsi?: Series
  stats?: {
    high_52w: number | null
    low_52w: number | null
    avg_volume_20d: number | null
    returns: Record<"1w" | "1mo" | "3mo" | "1y", number | null>
  }
}

export type SignalEvidence = {
  events: number
  avg_return_pct: number | null
  baseline_avg_return_pct: number | null
  positive_pct: number | null
  edge_vs_baseline_pct: number | null
  edge_ci95_pct?: [number, number]
  confidence: string
}
export type Signal = {
  key: string
  type: string
  detail: string
  direction: "bullish" | "bearish" | "neutral"
  evidence?: Record<string, SignalEvidence>
}
export type SignalReport = { symbol: string; as_of: string; confirmed: boolean; signals: Signal[]; methodology: string | null }

export type ScanRow = { symbol: string; price: number; rsi: number | null; as_of: string; confirmed: boolean; signals: Signal[] }
export type Scan = {
  date: string
  scope: string
  note: string | null
  basis: string
  methodology: string | null
  total_in_universe: number
  scanned: number
  errors: number
  alerts: ScanRow[]
  stale: boolean
}

const MINUTE = 60_000

/** GET with a shared cache: pages reuse each other's data and show it at once while it refreshes. */
export function useApi<T>(path: string | null, options?: SWRConfiguration<T, Error>) {
  return useSWR<T, Error>(path, (p: string) => apiJson<T>(p), {
    dedupingInterval: 15_000,
    revalidateOnFocus: false,
    errorRetryCount: 3,
    ...options,
  })
}

export function useMarketStatus() {
  return useApi<MarketStatus>("/market-status", { refreshInterval: MINUTE })
}

/** Poll quickly during market hours; prices do not change outside them. */
function useLiveInterval() {
  const { data } = useMarketStatus()
  return data?.is_open ? MINUTE : 10 * MINUTE
}

export const useIndexBoard = () => useApi<IndexBoard>("/index-board", { refreshInterval: useLiveInterval() })

export const useIndexHistory = (key: string, range: IndexRange) =>
  useApi<IndexHistory>(`/index-history/${encodeURIComponent(key)}?range=${range}`, {
    refreshInterval: range === "1d" ? 2 * MINUTE : 0,
    keepPreviousData: true,
  })

export const useNifty50 = () => useApi<StockRow[]>("/stocks", { refreshInterval: useLiveInterval() })

const QUOTES_PER_REQUEST = 60

/** Quotes for many symbols in one request. A symbol without a price is absent, never zero. */
export function useQuotes(symbols: string[]) {
  const refreshInterval = useLiveInterval()
  const wanted = Array.from(new Set(symbols)).sort()
  const { data, error, isLoading, isValidating, mutate } = useSWR<Record<string, Quote>, Error>(
    wanted.length ? ["/quotes", wanted.join(",")] : null,
    async () => {
      const batches: string[][] = []
      for (let i = 0; i < wanted.length; i += QUOTES_PER_REQUEST) batches.push(wanted.slice(i, i + QUOTES_PER_REQUEST))
      const results = await Promise.all(
        batches.map(b => apiJson<{ quotes: Record<string, Quote> }>(`/quotes?symbols=${encodeURIComponent(b.join(","))}`)),
      )
      return Object.assign({}, ...results.map(r => r.quotes))
    },
    { refreshInterval, keepPreviousData: true, revalidateOnFocus: false, dedupingInterval: 15_000 },
  )
  return { quotes: data || {}, error, isLoading, isValidating, refresh: () => mutate() }
}

export const useChart = (symbol: string, period: ChartPeriod) =>
  useApi<ChartData>(symbol ? `/chart/${encodeURIComponent(symbol)}?period=${period}` : null, {
    refreshInterval: useLiveInterval(),
  })

export const useSignals = (symbol: string) => useApi<SignalReport>(symbol ? `/signals/${encodeURIComponent(symbol)}` : null)

/** Headlines arrive first; while sentiment is still being added the hook asks again. */
export const useNews = (symbol?: string) =>
  useApi<News>(`/news${symbol ? `?stock=${encodeURIComponent(symbol)}` : ""}`, {
    refreshInterval: latest => (latest?.pending ? 15_000 : 10 * MINUTE),
  })

export type SymbolMatch = { symbol: string; name: string }
export const useSymbolSearch = (query: string) =>
  useApi<SymbolMatch[]>(query.trim() ? `/search?q=${encodeURIComponent(query.trim())}` : null, {
    keepPreviousData: true,
    dedupingInterval: 10 * MINUTE,
  })

export const stockHref = (symbol: string) => `/chart-analysis?stock=${encodeURIComponent(symbol)}`

/** Accepts what people type ("tcs.ns", " M&M ") and returns the NSE symbol. */
export const cleanSymbol = (text: string) => text.trim().toUpperCase().replace(/\.(NS|BO)$/, "")

/** Same rule as SYMBOL_RE in backend/marketdata/service.py. */
export const isSymbol = (text: string) => /^[A-Z0-9][A-Z0-9&-]{0,19}$/.test(text)
