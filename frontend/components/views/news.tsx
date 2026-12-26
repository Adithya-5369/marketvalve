"use client"

import { useState } from "react"
import { useRouter } from "next/navigation"
import { ArrowDown, ArrowUp, Minus, X } from "lucide-react"
import { cn } from "@/lib/utils"
import { timeAgo } from "@/lib/format"
import { cleanSymbol, useNews, type NewsItem } from "@/lib/market"
import { getSafeHref } from "@/lib/safe-links"
import { Button } from "@/components/ui/button"
import { EmptyState, ErrorState, PageHeader, Panel, RowsSkeleton, Segmented } from "@/components/panel"
import { RiskDisclaimer } from "@/components/risk-disclaimer"
import { SymbolInput } from "@/components/symbol-input"

type Filter = "all" | "Bullish" | "Bearish" | "Neutral"

export function NewsView({ stock }: { stock?: string }) {
  const router = useRouter()
  const symbol = stock ? cleanSymbol(stock) : ""
  const [query, setQuery] = useState("")
  const [filter, setFilter] = useState<Filter>("all")
  const { data, error, isLoading, mutate } = useNews(symbol || undefined)
  const [source, setSource] = useState("all")
  const sources = data?.sources || []
  const listed = data?.items || []
  const all = listed.filter(n => source === "all" || n.source === source)
  const items = all.filter(n => filter === "all" || n.sentiment === filter)
  const count = (s: Filter) => all.filter(n => n.sentiment === s).length
  const silent = sources.filter(s => !s.ok).map(s => s.name)
  const unrated = sources.filter(s => !s.ai_ok).map(s => s.name)

  return (
    <>
      <PageHeader title="News">
        Headlines from {sources.length ? listNames(sources.map(s => s.name)) : "Indian business news feeds"}.
        {data?.sentiment_enabled && " AI reads their tone and can be wrong, so read the article."}
        {data?.sentiment_enabled && unrated.length > 0 && ` ${listNames(unrated)} headlines have no tone, because its terms do not allow AI use.`}
      </PageHeader>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <SymbolInput
          value={query}
          onChange={setQuery}
          onSelect={s => {
            setQuery("")
            router.push(`/market-signals?stock=${encodeURIComponent(s)}`)
          }}
          placeholder="News about one company"
          className="w-full max-w-xs"
        />
        {symbol && (
          <Button variant="secondary" size="sm" onClick={() => router.push("/market-signals")}>
            {symbol} <X aria-label="Show all news" />
          </Button>
        )}
        {sources.length > 1 && (
          <Segmented
            label="Source"
            value={source}
            onChange={setSource}
            options={[{ value: "all", label: "All sources" }, ...sources.map(s => ({ value: s.name, label: s.name }))]}
          />
        )}
        {data?.sentiment_enabled && (
          <Segmented<Filter>
            label="Tone"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "all", label: `All (${all.length})` },
              { value: "Bullish", label: `Positive (${count("Bullish")})` },
              { value: "Bearish", label: `Negative (${count("Bearish")})` },
              { value: "Neutral", label: `Neutral (${count("Neutral")})` },
            ]}
          />
        )}
        {data?.pending && <p className="text-xs text-muted-foreground">Reading the tone of new headlines…</p>}
      </div>
      {silent.length > 0 && (
        <p className="mb-3 text-xs text-warn">{listNames(silent)} did not fully answer, so some headlines may be missing or old.</p>
      )}
      <Panel flush>
        {isLoading ? (
          <RowsSkeleton rows={10} />
        ) : error && !data ? (
          <ErrorState error={error} onRetry={() => mutate()} />
        ) : !items.length ? (
          <EmptyState title={symbol ? `No recent headline names ${symbol}` : "No headlines match"}>
            {symbol ? "Headlines are matched by company name and symbol." : "Choose another source or tone to see more."}
          </EmptyState>
        ) : (
          <ul className="divide-y">
            {items.map(n => (
              <Headline key={n.link || n.title} item={n} />
            ))}
          </ul>
        )}
      </Panel>
      {data?.sentiment_enabled && <RiskDisclaimer className="mt-3" />}
    </>
  )
}

const listNames = (names: string[]) => new Intl.ListFormat("en-IN").format(names)

const TONES = {
  Bullish: { label: "Positive", icon: ArrowUp, className: "text-up" },
  Bearish: { label: "Negative", icon: ArrowDown, className: "text-down" },
  Neutral: { label: "Neutral", icon: Minus, className: "text-muted-foreground" },
}

function Headline({ item: n }: { item: NewsItem }) {
  const href = getSafeHref(n.link)
  const tone = n.sentiment && TONES[n.sentiment]
  return (
    <li className="grid gap-x-6 gap-y-1 px-4 py-3 sm:grid-cols-[minmax(0,1fr)_6rem]">
      <div className="min-w-0">
        {href ? (
          <a href={href} target="_blank" rel="noopener noreferrer" className="text-sm font-medium hover:underline">
            {n.title}
          </a>
        ) : (
          <p className="text-sm font-medium">{n.title}</p>
        )}
        {n.desc && <p className="mt-0.5 line-clamp-2 max-w-[90ch] text-sm text-muted-foreground">{n.desc}</p>}
        <p className="mt-1 text-xs text-muted-foreground">
          {[n.source, timeAgo(n.date)].filter(Boolean).join(" · ")}
          {tone && n.reason && ` · AI note: ${n.reason}`}
        </p>
      </div>
      {tone && (
        <p className={cn("flex items-center gap-1 text-xs sm:justify-end sm:self-start", tone.className)}>
          <tone.icon className="h-3 w-3" aria-hidden /> {tone.label}
        </p>
      )}
    </li>
  )
}
