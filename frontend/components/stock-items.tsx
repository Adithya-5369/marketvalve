import { CalendarDays, FileText, Handshake, Newspaper, type LucideIcon } from "lucide-react"
import { cn } from "@/lib/utils"
import { formatDay, timeAgo } from "@/lib/format"
import type { Gap, StockItem } from "@/lib/market"
import { getSafeHref } from "@/lib/safe-links"

const KINDS: Record<StockItem["kind"], { label: string; icon: LucideIcon }> = {
  filing: { label: "Filing", icon: FileText },
  deal: { label: "Deal", icon: Handshake },
  event: { label: "Date", icon: CalendarDays },
  news: { label: "News", icon: Newspaper },
}

const GAPS: Record<Gap, string> = {
  filings: "company filings",
  events: "the event calendar",
  volume: "trading volume",
  indices: "index changes",
  news: "all news sources",
}

/** Says which sources did not answer, so "nothing found" is never read as "nothing happened". */
export function GapNote({ gaps, className }: { gaps: Gap[]; className?: string }) {
  if (!gaps.length) return null
  return (
    <p className={cn("text-xs text-warn", className)}>
      Could not fully check {gaps.map(g => GAPS[g] || g).join(" and ")}. Something may be missing here.
    </p>
  )
}

/** Filings, deals, dates and headlines about one stock, each with its source and time. */
export function StockItems({ items, className }: { items: StockItem[]; className?: string }) {
  return (
    <ul className={cn("space-y-2.5", className)}>
      {items.map(item => {
        const { label, icon: Icon } = KINDS[item.kind]
        const href = getSafeHref(item.link)
        const when = item.kind === "event" || item.kind === "deal" ? formatDay(item.at) : timeAgo(item.at)
        return (
          <li key={item.id} className="flex gap-2.5 text-sm">
            <Icon className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
            <div className="min-w-0">
              <p className="leading-snug">
                {href ? (
                  <a href={href} target="_blank" rel="noopener noreferrer" className="font-medium hover:underline">
                    {item.title}
                  </a>
                ) : (
                  <span className="font-medium">{item.title}</span>
                )}
                {item.is_new && <span className="ml-2 rounded bg-primary/10 px-1.5 py-0.5 text-xs font-medium text-primary">New</span>}
              </p>
              {item.detail && <p className="mt-0.5 max-w-[80ch] break-words text-muted-foreground">{item.detail}</p>}
              <p className="mt-0.5 text-xs text-muted-foreground">{[label, item.source, when].filter(Boolean).join(" · ")}</p>
            </div>
          </li>
        )
      })}
    </ul>
  )
}
