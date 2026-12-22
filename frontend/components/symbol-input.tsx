"use client"

import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react"
import { cn } from "@/lib/utils"
import { cleanSymbol, useSymbolSearch } from "@/lib/market"
import { useDebounced } from "@/lib/use-debounced"
import { Input } from "@/components/ui/input"

type Props = {
  value: string
  onChange: (text: string) => void
  /** Called when a match is chosen, or when Enter is pressed on typed text. */
  onSelect: (symbol: string) => void
  id?: string
  placeholder?: string
  className?: string
}

/** Text box that suggests NSE shares by symbol or company name. */
export function SymbolInput({ value, onChange, onSelect, id, placeholder = "Company or NSE symbol", className }: Props) {
  const listId = useId()
  const root = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const { data } = useSymbolSearch(useDebounced(open ? value : "", 150))
  const matches = value.trim() ? data || [] : []

  useEffect(() => setActive(0), [value])
  useEffect(() => {
    const close = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener("pointerdown", close)
    return () => document.removeEventListener("pointerdown", close)
  }, [])

  function choose(symbol: string) {
    if (!symbol) return
    onChange(symbol)
    onSelect(symbol)
    setOpen(false)
  }

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === "Escape") setOpen(false)
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!matches.length) return
      e.preventDefault()
      setOpen(true)
      setActive(i => (i + (e.key === "ArrowDown" ? 1 : matches.length - 1)) % matches.length)
    }
    if (e.key === "Enter") {
      e.preventDefault()
      choose(open && matches[active] ? matches[active].symbol : cleanSymbol(value))
    }
  }

  const showing = open && matches.length > 0
  return (
    <div ref={root} className={cn("relative", className)}>
      <Input
        id={id}
        role="combobox"
        aria-expanded={showing}
        aria-controls={listId}
        aria-activedescendant={showing ? `${listId}-${active}` : undefined}
        autoComplete="off"
        spellCheck={false}
        placeholder={placeholder}
        value={value}
        onFocus={() => setOpen(true)}
        onKeyDown={onKeyDown}
        onChange={e => {
          onChange(e.target.value)
          setOpen(true)
        }}
      />
      {showing && (
        <ul id={listId} role="listbox" className="absolute inset-x-0 top-full z-20 mt-1 max-h-64 min-w-64 overflow-y-auto rounded-md border bg-popover p-1 shadow-lg">
          {matches.map((m, i) => (
            <li
              key={m.symbol}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              onPointerEnter={() => setActive(i)}
              onClick={() => choose(m.symbol)}
              className={cn("flex cursor-pointer items-baseline gap-2 rounded px-2 py-1.5 text-sm", i === active && "bg-accent")}
            >
              <span className="font-medium">{m.symbol}</span>
              <span className="truncate text-xs text-muted-foreground">{m.name}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
