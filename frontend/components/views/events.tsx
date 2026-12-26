"use client"

import { useState } from "react"
import Link from "next/link"
import { formatDay } from "@/lib/format"
import { stockHref, useEvents, type CompanyEvent } from "@/lib/market"
import { useOwnSymbols } from "@/lib/user-data"
import { Button } from "@/components/ui/button"
import { EmptyState, ErrorState, PageHeader, Panel, RowsSkeleton, Segmented } from "@/components/panel"
import { GapNote } from "@/components/stock-items"

type Scope = "mine" | "all"
type Kind = "all" | "results" | "dividend" | "other"

const KINDS: { value: Kind; label: string }[] = [
  { value: "all", label: "All" },
  { value: "results", label: "Results" },
  { value: "dividend", label: "Dividends" },
  { value: "other", label: "Other" },
]
const PAGE = 60

const kindOf = (e: CompanyEvent): Kind => (e.kind === "results" || e.kind === "dividend" ? e.kind : "other")

export function EventsView() {
  const { data, error, isLoading, mutate } = useEvents()
  const { symbols, ready } = useOwnSymbols()
  const [chosen, setChosen] = useState<Scope | null>(null)
  const [kind, setKind] = useState<Kind>("all")
  const [limit, setLimit] = useState(PAGE)
  const scope: Scope = chosen ?? (ready && !symbols.length ? "all" : "mine")

  const own = new Set(symbols)
  const rows = (data?.events || []).filter(e => (scope === "all" || own.has(e.symbol)) && (kind === "all" || kindOf(e) === kind))
  const days = new Map<string, CompanyEvent[]>()
  for (const e of rows.slice(0, limit)) days.set(e.date, [...(days.get(e.date) || []), e])

  return (
    <>
      <PageHeader title="Events">
        Board meetings, results and ex-dates that companies have announced to NSE{data && `, up to ${formatDay(data.until)}`}. A company that has not
        announced a date yet is not listed.
      </PageHeader>
      <div className="mb-4 flex flex-wrap gap-3">
        <Segmented<Scope>
          label="Companies"
          value={scope}
          onChange={s => {
            setChosen(s)
            setLimit(PAGE)
          }}
          options={[
            { value: "mine", label: "My stocks" },
            { value: "all", label: "All companies" },
          ]}
        />
        <Segmented<Kind>
          label="Event type"
          value={kind}
          onChange={k => {
            setKind(k)
            setLimit(PAGE)
          }}
          options={KINDS}
        />
      </div>
      {data && <GapNote gaps={data.gaps} className="mb-3" />}
      {(isLoading && !data) || !ready ? (
        <Panel flush>
          <RowsSkeleton rows={8} />
        </Panel>
      ) : !data ? (
        <Panel flush>
          <ErrorState error={error} onRetry={() => mutate()} />
        </Panel>
      ) : !rows.length ? (
        <Panel flush>
          <EmptyState
            title={scope === "mine" ? "No dates announced for your stocks" : "No dates of this type announced"}
            action={
              scope === "mine" && (
                <Button size="sm" variant="outline" onClick={() => setChosen("all")}>
                  Show all companies
                </Button>
              )
            }
          >
            {scope === "mine" && (symbols.length ? "Companies usually announce a date a few days to a few weeks before it." : "Add holdings or follow stocks to see their dates here.")}
          </EmptyState>
        </Panel>
      ) : (
        <div className="space-y-4">
          {Array.from(days, ([day, events]) => (
            <Panel key={day} title={dayTitle(day)} flush>
              <ul className="divide-y pt-1">
                {events.map(e => (
                  <li key={e.id} className="grid gap-x-6 gap-y-1 px-4 py-2.5 text-sm sm:grid-cols-[14rem_minmax(0,1fr)]">
                    <div className="min-w-0">
                      <Link href={stockHref(e.symbol)} className="font-medium hover:underline">
                        {e.symbol}
                      </Link>
                      <p className="truncate text-xs text-muted-foreground">{e.company}</p>
                    </div>
                    <div className="min-w-0">
                      <p>{e.title}</p>
                      {e.detail && <p className="mt-0.5 max-w-[80ch] break-words text-xs text-muted-foreground">{e.detail}</p>}
                    </div>
                  </li>
                ))}
              </ul>
            </Panel>
          ))}
          {rows.length > limit && (
            <Button variant="outline" size="sm" onClick={() => setLimit(limit + PAGE)}>
              Show more ({rows.length - limit})
            </Button>
          )}
          <p className="text-xs text-muted-foreground">Source: NSE. Companies can change a date; check the filing before you act on it.</p>
        </div>
      )}
    </>
  )
}

/** "Mon, 28 Dec 2026", with today and tomorrow named. Dates are Indian calendar days. */
function dayTitle(day: string) {
  const india = (offset: number) => new Date(Date.now() + offset * 86_400_000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" })
  const weekday = new Date(`${day}T00:00:00Z`).toLocaleDateString("en-IN", { weekday: "short", timeZone: "UTC" })
  const name = day === india(0) ? "Today" : day === india(1) ? "Tomorrow" : weekday
  return `${name}, ${formatDay(day)}`
}
