"use client"

import { useRef, useState } from "react"
import { Upload } from "lucide-react"
import { toast } from "sonner"
import { apiJson } from "@/lib/api"
import { formatPrice, formatQty } from "@/lib/format"
import { ImportError, MAX_FILE_BYTES, mergeRows, parseHoldings, type ImportedRow } from "@/lib/import-holdings"
import { symbolsForIsins, type Quote } from "@/lib/market"
import { useStockHoldings, type StockHolding } from "@/lib/user-data"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"

type Row = StockHolding & { label: string; priced: boolean | null }
type Preview = { rows: Row[]; unmatched: ImportedRow[]; skipped: number; pledged: boolean }

const MAX_HOLDINGS = 500 // limit in firestore.rules

/** Which of these symbols have a price. null when prices could not be checked. */
async function pricedSymbols(symbols: string[]): Promise<Set<string> | null> {
  try {
    const priced = new Set<string>()
    for (let i = 0; i < symbols.length; i += 60) {
      const part = await apiJson<{ quotes: Record<string, Quote> }>(`/quotes?symbols=${encodeURIComponent(symbols.slice(i, i + 60).join(","))}`)
      Object.keys(part.quotes).forEach(s => priced.add(s))
    }
    return priced.size ? priced : null
  } catch {
    return null
  }
}

async function readFile(file: File): Promise<Preview> {
  if (file.size > MAX_FILE_BYTES) throw new ImportError("This file is larger than 5 MB. Choose the holdings file only.")
  const { rows, skipped, pledged } = parseHoldings(file.name, new Uint8Array(await file.arrayBuffer()))
  if (rows.length > MAX_HOLDINGS) throw new ImportError(`This file has ${rows.length} rows. Up to ${MAX_HOLDINGS} can be imported.`)

  // A symbol from the file is used as it is; only names without one need a lookup.
  const isins = Array.from(new Set(rows.filter(r => !r.symbol && r.isin).map(r => r.isin!)))
  const found = isins.length ? await symbolsForIsins(isins) : {}
  const known = rows.map(r => ({ row: r, symbol: r.symbol || (r.isin && found[r.isin]?.symbol) || null }))
  const merged = mergeRows(known.flatMap(({ row, symbol }) => (symbol ? [{ symbol, label: row.label, qty: row.qty, avg_price: row.avg_price }] : [])))
  const priced = await pricedSymbols(merged.map(r => r.symbol))
  return {
    rows: merged.map(r => ({ ...r, priced: priced ? priced.has(r.symbol) : null })),
    unmatched: known.filter(k => !k.symbol).map(k => k.row),
    skipped,
    pledged,
  }
}

/** Reads a broker's holdings file on this device, shows what will change, then saves it. */
export function ImportHoldings() {
  const { items, synced, update } = useStockHoldings()
  const input = useRef<HTMLInputElement>(null)
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [preview, setPreview] = useState<Preview | null>(null)
  const [off, setOff] = useState<Set<string>>(new Set())

  const owned = new Map(items.map(h => [h.symbol, h]))
  const chosen = (preview?.rows || []).filter(r => !off.has(r.symbol))

  function reset(next: boolean) {
    setOpen(next)
    setPreview(null)
    setError("")
    setBusy(false)
  }

  async function read(file: File) {
    setBusy(true)
    setError("")
    try {
      const result = await readFile(file)
      setPreview(result)
      setOff(new Set(result.rows.filter(r => r.priced === false).map(r => r.symbol)))
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : "The file could not be read.")
    } finally {
      setBusy(false)
    }
  }

  function save() {
    const next = new Map(chosen.map(({ symbol, qty, avg_price }) => [symbol, { symbol, qty, avg_price }]))
    if (new Set([...owned.keys(), ...next.keys()]).size > MAX_HOLDINGS) return setError(`Up to ${MAX_HOLDINGS} holdings can be saved.`)
    let before: StockHolding[] | undefined
    update(all => {
      before = all
      const kept = all.map(h => next.get(h.symbol) || h)
      const known = new Set(all.map(h => h.symbol))
      return [...kept, ...Array.from(next.values()).filter(h => !known.has(h.symbol))]
    })
    toast(`Imported ${next.size} stock${next.size === 1 ? "" : "s"}`, {
      duration: 15_000,
      action: { label: "Undo", onClick: () => before && update(() => before!) },
    })
    reset(false)
  }

  return (
    <>
      <Button variant="outline" size="sm" className="h-8 text-foreground" disabled={!synced} onClick={() => reset(true)}>
        <Upload /> Import from broker
      </Button>
      <Dialog open={open} onOpenChange={reset}>
        <DialogContent className="max-h-[90dvh] max-w-2xl grid-rows-[auto_auto_minmax(0,1fr)_auto] overflow-hidden">
          <DialogTitle className="pr-6 text-base">Import holdings</DialogTitle>
          <DialogDescription>
            {preview
              ? "Check the list, then import. Quantity and average price replace what you have for the same stock. Your other holdings stay."
              : "Choose the holdings file from your broker, in Excel or CSV format. It is read on this device and not uploaded."}
          </DialogDescription>

          {preview ? (
            <PreviewTable preview={preview} owned={owned} off={off} onToggle={s => setOff(prev => toggled(prev, s))} />
          ) : (
            <div className="space-y-2 text-sm">
              <p>
                <strong className="font-medium">Zerodha:</strong> open Holdings in Kite or Console on a computer and use the download link.
              </p>
              <p>
                <strong className="font-medium">Groww:</strong> open your profile, then Reports, and download the stocks holdings statement.
              </p>
              <p className="text-muted-foreground">Files from other brokers work too if they have columns for the stock, the quantity and the average price.</p>
            </div>
          )}

          <div className="space-y-3">
            {error && (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}
            <input
              ref={input}
              type="file"
              accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              className="hidden"
              aria-label="Holdings file"
              onChange={e => {
                const file = e.target.files?.[0]
                e.target.value = "" // so the same file can be chosen again
                if (file) read(file)
              }}
            />
            <div className="flex flex-wrap gap-2">
              {preview && (
                <Button disabled={!chosen.length} onClick={save}>
                  Import {chosen.length} stock{chosen.length === 1 ? "" : "s"}
                </Button>
              )}
              <Button variant={preview ? "outline" : "default"} disabled={busy} onClick={() => input.current?.click()}>
                {busy ? "Reading the file…" : preview ? "Choose another file" : "Choose file"}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  )
}

function toggled(set: Set<string>, value: string) {
  const next = new Set(set)
  if (!next.delete(value)) next.add(value)
  return next
}

function changeOf(row: Row, own: StockHolding | undefined) {
  if (!own) return "New"
  return own.qty === row.qty && own.avg_price === row.avg_price ? "No change" : `Was ${formatQty(own.qty)} at ${formatPrice(own.avg_price)}`
}

function PreviewTable({
  preview,
  owned,
  off,
  onToggle,
}: {
  preview: Preview
  owned: Map<string, StockHolding>
  off: Set<string>
  onToggle: (symbol: string) => void
}) {
  return (
    <div className="min-h-0 space-y-3 overflow-y-auto">
      {preview.rows.length > 0 && (
        <div className="table-scroll rounded-md border">
          <table className="data-table">
            <thead>
              <tr>
                <th>Stock</th>
                <th className="num">Quantity</th>
                <th className="num">Average</th>
                <th>Change</th>
              </tr>
            </thead>
            <tbody>
              {preview.rows.map(r => (
                <tr key={r.symbol}>
                  <td>
                    <label className="flex cursor-pointer items-start gap-2.5">
                      <input
                        type="checkbox"
                        className="mt-0.5 h-4 w-4 shrink-0 accent-[hsl(var(--primary))]"
                        checked={!off.has(r.symbol)}
                        onChange={() => onToggle(r.symbol)}
                      />
                      <span className="min-w-0">
                        <span className="font-medium">{r.symbol}</span>
                        {r.label.toUpperCase() !== r.symbol && <span className="block text-xs text-muted-foreground">{r.label}</span>}
                        {r.priced === false && <span className="block text-xs text-warn">No price found on NSE</span>}
                      </span>
                    </label>
                  </td>
                  <td className="num">{formatQty(r.qty)}</td>
                  <td className="num">{formatPrice(r.avg_price)}</td>
                  <td className="text-xs text-muted-foreground">{changeOf(r, owned.get(r.symbol))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {preview.unmatched.length > 0 && (
        <p className="text-sm text-warn">
          Not found on NSE, add by hand if needed: {preview.unmatched.map(r => r.label).join(", ")}.
        </p>
      )}
      {preview.skipped > 0 && (
        <p className="text-xs text-muted-foreground">
          {preview.skipped} row{preview.skipped === 1 ? "" : "s"} without a quantity or an average price left out.
        </p>
      )}
      {preview.pledged && (
        <p className="text-sm text-warn">This file lists pledged shares in separate columns. They are not added here, so check those quantities.</p>
      )}
    </div>
  )
}
