"use client"

import { useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { X } from "lucide-react"
import { cn } from "@/lib/utils"
import { formatCompact, formatPrice } from "@/lib/format"
import { cleanSymbol, stockHref, useApi } from "@/lib/market"
import { useFeatures } from "@/lib/features"
import { getSafeHref } from "@/lib/safe-links"
import { Button } from "@/components/ui/button"
import { EmptyState, ErrorState, PageHeader, Panel, RowsSkeleton, Segmented } from "@/components/panel"
import { RiskDisclaimer } from "@/components/risk-disclaimer"
import { SymbolInput } from "@/components/symbol-input"

type Deal = { symbol: string; name: string; type: string; client: string; side: string; qty: number | null; price: number | null; value: number | null; date: string }
type Filing = { symbol: string; company: string; subject: string; detail: string; link: string; date: string; high_impact: boolean }
type Insider = { symbol: string; person: string; category: string; action: string; qty: string; value: string; date: string }
type Result = { symbol: string; period: string; date: string; link: string | null }
type Briefing = { symbol: string; subject: string; date: string; type: string }
type RadarData = {
  date: string
  stale: boolean
  deals: Deal[]
  corporate_filings: Filing[]
  insider_trades: Insider[]
  quarterly_results: Result[]
  management_commentary: Briefing[]
}
type Tab = "deals" | "filings" | "insiders" | "results" | "briefings"

export function RadarView({ stock }: { stock?: string }) {
  const router = useRouter()
  const symbol = stock ? cleanSymbol(stock) : ""
  const [query, setQuery] = useState("")
  const [chosen, setTab] = useState<Tab>("deals")
  const { flags, loaded } = useFeatures()
  const enabled = loaded && flags.opportunity_radar
  const { data, error, isLoading, mutate } = useApi<RadarData>(
    enabled ? `/radar${symbol ? `?stock=${encodeURIComponent(symbol)}` : ""}` : null,
    { dedupingInterval: 2 * 60_000 },
  )

  if (loaded && !enabled) {
    return (
      <>
        <PageHeader title="Radar" />
        <Panel flush>
          <EmptyState title="Radar is off in this deployment">It uses NSE website data that is allowed for personal use only.</EmptyState>
        </Panel>
      </>
    )
  }

  // NSE often returns nothing for the last three; a tab for them would only be a dead end.
  const all: { value: Tab; label: string; count: number }[] = [
    { value: "deals", label: "Bulk and block deals", count: data?.deals.length || 0 },
    { value: "filings", label: "Filings", count: data?.corporate_filings.length || 0 },
    { value: "insiders", label: "Insider trades", count: data?.insider_trades.length || 0 },
    { value: "results", label: "Results", count: data?.quarterly_results.length || 0 },
    { value: "briefings", label: "Investor meets", count: data?.management_commentary.length || 0 },
  ]
  const tabs = all.filter(t => t.value === "deals" || t.value === "filings" || t.count > 0)
  const tab = tabs.some(t => t.value === chosen) ? chosen : "deals"

  return (
    <>
      <PageHeader title="Radar">Large trades and company filings reported to NSE. They are facts to look into, not recommendations.</PageHeader>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <SymbolInput
          value={query}
          onChange={setQuery}
          onSelect={s => {
            setQuery("")
            router.push(`/radar?stock=${encodeURIComponent(s)}`)
          }}
          placeholder="Show one company"
          className="w-full max-w-xs"
        />
        {symbol && (
          <Button variant="secondary" size="sm" onClick={() => router.push("/radar")}>
            {symbol} <X aria-label="Show all companies" />
          </Button>
        )}
        <Segmented<Tab> label="Report type" value={tab} onChange={setTab} options={tabs.map(t => ({ value: t.value, label: data ? `${t.label} (${t.count})` : t.label }))} />
      </div>
      <Panel flush>
        {isLoading || !loaded ? (
          <RowsSkeleton rows={8} />
        ) : error ? (
          <ErrorState error={error} onRetry={() => mutate()} />
        ) : data ? (
          <TabContent tab={tab} data={data} symbol={symbol} />
        ) : null}
      </Panel>
      <p className="mt-3 text-xs text-muted-foreground">
        Source: NSE. {data && `Loaded ${data.date}${data.stale ? " (last result received)" : ""}.`}
      </p>
      <RiskDisclaimer className="mt-3" />
    </>
  )
}

function Symbol({ children }: { children: string }) {
  return (
    <Link href={stockHref(children)} className="font-medium hover:underline">
      {children}
    </Link>
  )
}

function TabContent({ tab, data, symbol }: { tab: Tab; data: RadarData; symbol: string }) {
  const forWhom = symbol ? ` for ${symbol}` : ""
  if (tab === "deals") return <Deals rows={data.deals} forWhom={forWhom} />
  if (tab === "filings") return <Filings rows={data.corporate_filings} forWhom={forWhom} />
  if (tab === "insiders") {
    return (
      <Table head={["Stock", "Person", "Role", "Action", "#Quantity", "#Value", "Date"]}>
        {data.insider_trades.map((t, i) => (
          <tr key={i}>
            <td>
              <Symbol>{t.symbol}</Symbol>
            </td>
            <td>{t.person || "–"}</td>
            <td>{t.category || "–"}</td>
            <td>{t.action || "Not stated"}</td>
            <td className="num">{formatCompact(Number(t.qty) || null)}</td>
            <td className="num">{Number(t.value) ? `₹${formatCompact(Number(t.value))}` : "–"}</td>
            <td className="whitespace-nowrap">{t.date}</td>
          </tr>
        ))}
      </Table>
    )
  }
  if (tab === "results") {
    return (
      <Table head={["Stock", "Period", "Filed", ""]}>
        {data.quarterly_results.map((r, i) => {
          const href = getSafeHref(r.link)
          return (
            <tr key={i}>
              <td>
                <Symbol>{r.symbol}</Symbol>
              </td>
              <td>{r.period}</td>
              <td className="whitespace-nowrap">{r.date}</td>
              <td className="text-right">{href && <Document href={href} />}</td>
            </tr>
          )
        })}
      </Table>
    )
  }
  return (
    <Table head={["Stock", "Type", "Subject", "Date"]}>
      {data.management_commentary.map((c, i) => (
        <tr key={i}>
          <td>
            <Symbol>{c.symbol}</Symbol>
          </td>
          <td className="whitespace-nowrap">{c.type}</td>
          <td>{c.subject}</td>
          <td className="whitespace-nowrap">{c.date.slice(0, 11)}</td>
        </tr>
      ))}
    </Table>
  )
}

/** `head` labels starting with # are numeric columns. */
function Table({ head, children }: { head: string[]; children: React.ReactNode }) {
  return (
    <div className="table-scroll">
      <table className="data-table min-w-[44rem]">
        <thead>
          <tr>
            {head.map(h => (
              <th key={h} className={h.startsWith("#") ? "num" : ""}>
                {h.replace("#", "")}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  )
}

const Document = ({ href }: { href: string }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className="whitespace-nowrap text-primary hover:underline">
    Open filing
  </a>
)

function Deals({ rows, forWhom }: { rows: Deal[]; forWhom: string }) {
  const [side, setSide] = useState<"all" | "BUY" | "SELL">("all")
  const [limit, setLimit] = useState(30)
  if (!rows.length) return <EmptyState title={`No bulk or block deals${forWhom}`}>NSE publishes these after the market closes.</EmptyState>
  const shown = rows.filter(d => side === "all" || d.side.toUpperCase() === side).sort((a, b) => (b.value ?? 0) - (a.value ?? 0))
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-2.5">
        <p className="text-xs text-muted-foreground">Largest value first</p>
        <Segmented
          label="Side"
          value={side}
          onChange={setSide}
          options={[
            { value: "all", label: "All" },
            { value: "BUY", label: "Buys" },
            { value: "SELL", label: "Sells" },
          ]}
        />
      </div>
      <Table head={["Stock", "Client", "Side", "#Quantity", "#Price", "#Value", "Date"]}>
        {shown.slice(0, limit).map((d, i) => (
          <tr key={i} className="hover:bg-accent/40">
            <td>
              <Symbol>{d.symbol}</Symbol>
              <span className="block text-xs text-muted-foreground">{d.type}</span>
            </td>
            <td className="max-w-[26rem]">{d.client}</td>
            <td className={cn("font-medium", d.side.toUpperCase() === "BUY" ? "text-up" : "text-down")}>{d.side.toUpperCase() === "BUY" ? "Buy" : "Sell"}</td>
            <td className="num">{formatCompact(d.qty)}</td>
            <td className="num">{formatPrice(d.price)}</td>
            <td className="num font-medium">{d.value ? `₹${formatCompact(d.value)}` : "–"}</td>
            <td className="whitespace-nowrap">{d.date}</td>
          </tr>
        ))}
      </Table>
      {shown.length > limit && (
        <div className="border-t p-3 text-center">
          <Button size="sm" variant="outline" onClick={() => setLimit(limit + 50)}>
            Show more ({shown.length - limit} left)
          </Button>
        </div>
      )}
    </>
  )
}

function Filings({ rows, forWhom }: { rows: Filing[]; forWhom: string }) {
  if (!rows.length) return <EmptyState title={`No recent filings${forWhom}`} />
  return (
    <ul className="divide-y">
      {rows.map((f, i) => {
        const href = getSafeHref(f.link)
        return (
          <li key={i} className="flex flex-wrap items-start justify-between gap-x-6 gap-y-1 px-4 py-3 text-sm">
            <div className="min-w-0 flex-1 basis-72">
              <p>
                <Symbol>{f.symbol}</Symbol> <span className="font-medium">{f.subject}</span>
                {f.high_impact && <span className="ml-2 rounded border border-primary/40 px-1.5 text-xs text-primary">Key topic</span>}
              </p>
              {f.detail && <p className="mt-0.5 line-clamp-2 max-w-[90ch] text-muted-foreground">{f.detail}</p>}
            </div>
            <div className="flex items-center gap-4 text-xs text-muted-foreground">
              {f.date.slice(0, 17)}
              {href && <Document href={href} />}
            </div>
          </li>
        )
      })}
    </ul>
  )
}
