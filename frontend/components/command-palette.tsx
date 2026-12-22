"use client"

import { useEffect, useState } from "react"
import { useRouter } from "next/navigation"
import { CandlestickChart } from "lucide-react"
import { stockHref, useSymbolSearch } from "@/lib/market"
import { useStockHoldings, useWatchlist } from "@/lib/user-data"
import { useDebounced } from "@/lib/use-debounced"
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog"
import { Command, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command"
import type { NavItem } from "@/components/app-shell"

type Props = { open: boolean; onOpenChange: (open: boolean) => void; pages: NavItem[] }

/** Ctrl+K search over every NSE share and every page. */
export function CommandPalette({ open, onOpenChange, pages }: Props) {
  const router = useRouter()
  const [query, setQuery] = useState("")
  const text = query.trim().toLowerCase()
  const { data: found, isLoading } = useSymbolSearch(useDebounced(query, 150))
  const { items: watched } = useWatchlist()
  const { items: held } = useStockHoldings()

  useEffect(() => {
    if (!open) setQuery("")
  }, [open])

  const mine = Array.from(new Set([...held.map(h => h.symbol), ...watched])).slice(0, 6)
  const stocks = text ? found || [] : mine.map(symbol => ({ symbol, name: "" }))
  const matchingPages = pages.filter(p => p.label.toLowerCase().includes(text))

  function go(href: string) {
    onOpenChange(false)
    router.push(href)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent aria-describedby={undefined} className="top-[12vh] translate-y-0 overflow-hidden p-0 [&>button]:hidden">
        <DialogTitle className="sr-only">Search</DialogTitle>
        {/* Results are already filtered: by the server for stocks, above for pages. */}
        <Command shouldFilter={false} label="Search stocks and pages">
          <CommandInput value={query} onValueChange={setQuery} placeholder="Company name, NSE symbol or page" />
          <CommandList className="max-h-[60vh]">
            {stocks.length > 0 && (
              <CommandGroup heading={text ? "Stocks" : "Your stocks"}>
                {stocks.map(s => (
                  <CommandItem key={s.symbol} value={`stock:${s.symbol}`} onSelect={() => go(stockHref(s.symbol))}>
                    <CandlestickChart className="mr-1 text-muted-foreground" />
                    <span className="font-medium">{s.symbol}</span>
                    <span className="truncate text-muted-foreground">{s.name}</span>
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
            {matchingPages.length > 0 && (
              <CommandGroup heading="Pages">
                {matchingPages.map(({ href, label, icon: Icon }) => (
                  <CommandItem key={href} value={`page:${href}`} onSelect={() => go(href)}>
                    <Icon className="mr-1 text-muted-foreground" />
                    {label}
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
            {text && !stocks.length && !matchingPages.length && (
              <p className="px-4 py-8 text-center text-sm text-muted-foreground">
                {isLoading ? "Searching…" : `No NSE share or page matches “${query.trim()}”.`}
              </p>
            )}
          </CommandList>
        </Command>
      </DialogContent>
    </Dialog>
  )
}
