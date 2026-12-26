"use client"

import Link from "next/link"
import { Info } from "lucide-react"
import { formatDay, formatPct } from "@/lib/format"
import { stockHref, usePortfolioCheck, type PortfolioCheck } from "@/lib/market"
import { useStockHoldings } from "@/lib/user-data"
import { Button } from "@/components/ui/button"
import { Change, EmptyState, ErrorState, Panel, RowsSkeleton, sourceName } from "@/components/panel"
import { RiskDisclaimer } from "@/components/risk-disclaimer"

const PERIODS = { "1mo": "1 month", "3mo": "3 months", "6mo": "6 months", "1y": "1 year" }
const STOCKS_SHOWN = 8

/** How spread out the shares are, and how the same quantities did next to the Nifty 50. */
export function PortfolioCheckTab() {
  const { items, ready } = useStockHoldings()
  const { data, error, isLoading, mutate } = usePortfolioCheck(ready ? items : [])

  if (ready && !items.length) {
    return (
      <Panel flush>
        <EmptyState
          title="No stocks to check yet"
          action={
            <Button asChild size="sm">
              <Link href="/portfolio">Add stocks</Link>
            </Button>
          }
        >
          Add your shares first. The check covers shares only, not mutual funds.
        </EmptyState>
      </Panel>
    )
  }
  if (!data) {
    return (
      <Panel flush>
        {error && !isLoading ? (
          <ErrorState error={error} onRetry={() => mutate()} />
        ) : (
          <>
            <p role="status" className="px-4 pt-3.5 text-sm text-muted-foreground">
              Reading two years of prices for your shares. This can take a few seconds.
            </p>
            <RowsSkeleton />
          </>
        )}
      </Panel>
    )
  }
  if (!data.positions.length) {
    return (
      <Panel flush>
        <EmptyState title="No prices found for your shares">Check the symbols on the Stocks tab, or try again in a few minutes.</EmptyState>
      </Panel>
    )
  }

  const rest = data.positions.slice(STOCKS_SHOWN)
  return (
    <div className="space-y-4">
      <Panel title="What stands out" aside="Shares only, without mutual funds">
        {data.flags.length ? (
          <ul className="space-y-2.5 text-sm">
            {data.flags.map(f => (
              <li key={f.key} className="flex gap-2.5">
                <Info className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden />
                <span>
                  <span className="font-medium">{f.text}</span> <span className="text-muted-foreground">{f.rule}</span>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm">No single share or sector is unusually large by common rules of thumb.</p>
        )}
        {data.unpriced.length > 0 && <p className="mt-3 text-xs text-warn">Left out, no prices found: {data.unpriced.join(", ")}.</p>}
      </Panel>

      <Returns data={data} />

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="By sector">
          <Weights rows={data.sectors.map(s => ({ key: s.name, label: s.name, hint: s.symbols.join(", "), pct: s.weight_pct }))} />
        </Panel>
        <Panel title="By share">
          <Weights
            rows={[
              ...data.positions.slice(0, STOCKS_SHOWN).map(p => ({ key: p.symbol, label: p.symbol, href: stockHref(p.symbol), hint: p.sector, pct: p.weight_pct })),
              ...(rest.length
                ? [{ key: "rest", label: `${rest.length} others`, hint: rest.map(p => p.symbol).join(", "), pct: rest.reduce((sum, p) => sum + p.weight_pct, 0) }]
                : []),
            ]}
          />
        </Panel>
      </div>
      <RiskDisclaimer />
    </div>
  )
}

function Returns({ data }: { data: PortfolioCheck }) {
  const missing = Array.from(new Set(data.returns.flatMap(r => r.missing)))
  return (
    <Panel title="Next to the Nifty 50" flush aside={`Closing prices to ${formatDay(data.as_of)} · ${sourceName(data.source)}`}>
      <div className="table-scroll pt-1">
        <table className="data-table">
          <thead>
            <tr>
              <th>Period</th>
              <th className="num">Your shares</th>
              <th className="num">Nifty 50</th>
              <th className="num">Difference</th>
            </tr>
          </thead>
          <tbody>
            {data.returns.map(r => (
              <tr key={r.period}>
                <td className="whitespace-nowrap">{PERIODS[r.period]}</td>
                <td className="num">
                  <Change value={r.portfolio_pct} />
                </td>
                <td className="num">
                  <Change value={r.nifty_pct} />
                </td>
                <td className="num font-medium">{r.difference_pct == null ? "–" : `${formatPct(r.difference_pct).replace("%", "")} points`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="space-y-1.5 px-4 pb-3.5 pt-3 text-xs text-muted-foreground">
        {data.max_drawdown_pct != null && (
          <p className="text-sm text-foreground">Largest fall from a high in the last year: {formatPct(data.max_drawdown_pct)}</p>
        )}
        {missing.length > 0 && <p>A dash means {missing.join(", ")} did not trade yet at the start of that period.</p>}
        <p className="max-w-[85ch]">{data.method}</p>
      </div>
    </Panel>
  )
}

function Weights({ rows }: { rows: { key: string; label: string; href?: string; hint: string; pct: number }[] }) {
  return (
    <ul className="space-y-3">
      {rows.map(r => (
        <li key={r.key} className="text-sm">
          <div className="flex items-baseline justify-between gap-4">
            <span className="flex min-w-0 items-baseline gap-2">
              {r.href ? (
                <Link href={r.href} className="shrink-0 font-medium hover:underline">
                  {r.label}
                </Link>
              ) : (
                <span className="shrink-0 font-medium">{r.label}</span>
              )}
              <span className="truncate text-xs text-muted-foreground" title={r.hint}>
                {r.hint}
              </span>
            </span>
            <span className="shrink-0">{r.pct.toFixed(1)}%</span>
          </div>
          <span aria-hidden className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-muted">
            <span className="block h-full rounded-full bg-primary" style={{ width: `${Math.min(100, r.pct)}%` }} />
          </span>
        </li>
      ))}
    </ul>
  )
}
