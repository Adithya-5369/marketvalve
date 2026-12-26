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
/** ok: the source answered. ai_ok: its terms let an AI model read its headlines. */
export type NewsSource = { name: string; ok: boolean; ai_ok: boolean }
export type News = { items: NewsItem[]; pending: boolean; sentiment_enabled: boolean; sources?: NewsSource[] }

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
  /** The pattern in plain words. */
  meaning?: string
  direction: "bullish" | "bearish" | "neutral"
  evidence?: Record<string, SignalEvidence>
}
export type SignalReport = { symbol: string; as_of: string; confirmed: boolean; signals: Signal[]; methodology: string | null }

export type ScanRow = {
  symbol: string
  name: string | null
  price: number
  rsi: number | null
  as_of: string
  confirmed: boolean
  change_pct: number | null
  /** Latest volume divided by the average of the 20 sessions before it. */
  volume_ratio: number | null
  high_52w: number
  low_52w: number
  from_high_pct: number | null
  from_low_pct: number | null
  high_20d: number
  low_20d: number
  from_sma50_pct: number | null
  from_sma200_pct: number | null
  usual_range_pct: number | null
  returns: Record<"1w" | "1mo" | "3mo" | "1y", number | null>
  next_event: { date: string; title: string; kind: CompanyEvent["kind"] } | null
  signals: Signal[]
}
export type Scan = {
  date: string
  scope: string
  note: string | null
  basis: string
  methodology: string | null
  total_in_universe: number
  scanned: number
  errors: number
  failed: string[]
  too_new: string[]
  /** Stocks with a pattern on the latest bar, and the rest. */
  alerts: ScanRow[]
  others: ScanRow[]
  as_of: string | null
  breadth: {
    stocks: number
    up: number
    down: number
    above_sma50: number
    above_sma200: number
    with_sma200: number
    near_high: number
    near_low: number
    unusual_volume: number
    near_pct: number
  }
  nifty_1mo_pct: number | null
  source: string
  gaps: Gap[]
  stale: boolean
}

/** One thing that happened to a company, with where it was published. */
export type StockItem = {
  id: string
  kind: "filing" | "deal" | "event" | "news"
  at: string
  title: string
  detail: string
  link: string | null
  source: string
  importance: "important" | "normal" | "routine"
  is_new?: boolean
}

/** Sources that did not answer. Anything listed here may be missing from the result. */
export type Gap = "filings" | "events" | "volume" | "indices" | "news"

export type MyDayStock = {
  symbol: string
  name: string | null
  change_pct: number | null
  last_price: number | null
  freshness: Freshness
  source: string | null
  items: StockItem[]
  more: number
}
export type MyDay = {
  generated_at: string
  from: string
  session_date: string | null
  stocks: MyDayStock[]
  quiet: string[]
  unpriced: string[]
  gaps: Gap[]
}

type Reference = { name: string; change_pct: number | null; shared: boolean }
export type WhyMoved = {
  symbol: string
  name: string | null
  change_pct: number | null
  session_date: string | null
  freshness: Freshness
  source: string
  verdict: "found" | "sector" | "market" | "small_move" | "no_clear_reason" | "incomplete" | "no_change_data"
  reasons: StockItem[]
  after_close: StockItem[]
  upcoming: StockItem[]
  volume_ratio: number | null
  market: Reference | null
  sector: Reference | null
  gaps: Gap[]
}

export type CompanyEvent = {
  id: string
  symbol: string
  company: string
  date: string
  type: "board_meeting" | "ex_date"
  kind: "results" | "dividend" | "bonus" | "split" | "buyback" | "rights" | "fund_raising" | "meeting"
  title: string
  detail: string
}
export type Events = { events: CompanyEvent[]; until: string; source: string; gaps: Gap[] }

export type PortfolioCheck = {
  positions: { symbol: string; value: number; weight_pct: number; sector: string }[]
  sectors: { name: string; weight_pct: number; symbols: string[] }[]
  returns: { period: "1mo" | "3mo" | "6mo" | "1y"; portfolio_pct: number | null; nifty_pct: number | null; difference_pct: number | null; missing: string[] }[]
  max_drawdown_pct: number | null
  flags: { key: string; text: string; rule: string }[]
  unpriced: string[]
  as_of: string | null
  value: number | null
  method: string
  source: string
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

const postJson = <T,>(path: string, body: unknown) =>
  apiJson<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })

const MY_DAY_SYMBOLS = 300

/** What happened to these stocks. Sent as a POST, so the list never appears in an address or a server log. */
export function useMyDay(symbols: string[], since: string | null, ready: boolean) {
  const wanted = Array.from(new Set(symbols)).sort().slice(0, MY_DAY_SYMBOLS)
  return useSWR<MyDay, Error>(
    ready && wanted.length ? ["/my-day", wanted.join(","), since] : null,
    () => postJson<MyDay>("/my-day", { symbols: wanted, since }),
    { refreshInterval: 10 * MINUTE, revalidateOnFocus: false, keepPreviousData: true, dedupingInterval: MINUTE, errorRetryCount: 2 },
  )
}

export const useWhyMoved = (symbol: string) => useApi<WhyMoved>(`/why/${encodeURIComponent(symbol)}`, { dedupingInterval: MINUTE })

export const useEvents = () => useApi<Events>("/events", { dedupingInterval: 10 * MINUTE })

export function usePortfolioCheck(holdings: { symbol: string; qty: number }[]) {
  const wanted = holdings.filter(h => h.qty > 0).map(({ symbol, qty }) => ({ symbol, qty }))
  return useSWR<PortfolioCheck, Error>(
    wanted.length ? ["/portfolio/check", JSON.stringify(wanted)] : null,
    () => postJson<PortfolioCheck>("/portfolio/check", { holdings: wanted }),
    { revalidateOnFocus: false, dedupingInterval: 10 * MINUTE, errorRetryCount: 2 },
  )
}

const ISINS_PER_REQUEST = 100

/** NSE symbols for the ISINs in a broker's file. An ISIN that NSE does not list is absent. */
export async function symbolsForIsins(isins: string[]): Promise<Record<string, SymbolMatch>> {
  const found: Record<string, SymbolMatch> = {}
  for (let i = 0; i < isins.length; i += ISINS_PER_REQUEST) {
    const part = await postJson<{ symbols: Record<string, SymbolMatch> }>("/isin", { isins: isins.slice(i, i + ISINS_PER_REQUEST) })
    Object.assign(found, part.symbols)
  }
  return found
}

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
