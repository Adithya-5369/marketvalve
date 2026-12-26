import { strFromU8, unzipSync } from "fflate"

/**
 * Reads the holdings file a broker offers for download (CSV or XLSX). It runs
 * in the browser: the file itself is never uploaded. Columns are found by their
 * titles, so extra columns and the lines above the table do not matter.
 * Tested with `npm test`.
 */

export type ImportedRow = {
  /** The company or symbol text from the file, for the preview. */
  label: string
  /** The NSE symbol when the file has one. */
  symbol: string | null
  isin: string | null
  qty: number
  avg_price: number
}
export type ImportedFile = { rows: ImportedRow[]; skipped: number; pledged: boolean }

/** An error whose message can be shown to the user. */
export class ImportError extends Error {}

export const MAX_FILE_BYTES = 5 * 1024 * 1024
const MAX_SHEET_BYTES = 30 * 1024 * 1024
const HEADER_SEARCH_ROWS = 60

const COLUMNS = {
  symbol: ["instrument", "symbol", "tradingsymbol", "stocksymbol", "nsesymbol", "scripsymbol"],
  name: ["stockname", "companyname", "company", "scripname", "securityname", "stock", "name"],
  isin: ["isin", "isincode", "isinno", "isinnumber"],
  qty: ["qty", "quantity", "quantityavailable", "totalquantity", "totalqty", "netqty", "netquantity", "holdingquantity", "availablequantity"],
  avg: ["avgcost", "averageprice", "averagebuyprice", "avgprice", "avgbuyprice", "averagecost", "averagecostprice", "avgcostprice", "buyaverage", "buyavg", "buyprice"],
} as const
type Column = keyof typeof COLUMNS

const ISIN = /^IN[A-Z0-9]{9}[0-9]$/
const SYMBOL = /^[A-Z0-9][A-Z0-9&-]{0,19}$/ // same rule as isSymbol in lib/market.ts
const SERIES = /-(EQ|BE|BZ|SM|ST)$/ // trading series that some brokers add to the symbol

export function parseHoldings(fileName: string, bytes: Uint8Array): ImportedFile {
  if (bytes.length > MAX_FILE_BYTES) throw new ImportError("This file is larger than 5 MB. Choose the holdings file only.")
  const isZip = bytes[0] === 0x50 && bytes[1] === 0x4b
  if (!isZip && /\.xls$/i.test(fileName)) throw new ImportError("This is an old Excel file (.xls). Open it, save it as .xlsx or .csv, and choose that one.")
  if (/\.pdf$/i.test(fileName)) throw new ImportError("PDF statements cannot be read. Download the Excel or CSV version.")
  const tables = isZip ? readXlsx(bytes) : [readCsv(new TextDecoder().decode(bytes))]
  for (const table of tables) {
    const found = readTable(table)
    if (found) return found
  }
  throw new ImportError("No holdings table was found. The file needs columns for the stock, the quantity and the average price.")
}

function readTable(table: string[][]): ImportedFile | null {
  const titles = (row: string[]) => row.map(cell => cell.toLowerCase().replace(/[^a-z]/g, ""))
  const find = (row: string[], column: Column) => {
    for (const title of COLUMNS[column]) {
      const at = row.indexOf(title)
      if (at >= 0) return at
    }
    return -1
  }
  for (let i = 0; i < Math.min(table.length, HEADER_SEARCH_ROWS); i++) {
    const header = titles(table[i])
    const at = Object.fromEntries((Object.keys(COLUMNS) as Column[]).map(c => [c, find(header, c)])) as Record<Column, number>
    if (at.qty < 0 || at.avg < 0 || (at.symbol < 0 && at.name < 0 && at.isin < 0)) continue

    const pledgedColumns = header.flatMap((title, n) => (title.includes("pledged") ? [n] : []))
    const rows: ImportedRow[] = []
    let skipped = 0
    let pledged = false
    for (const cells of table.slice(i + 1)) {
      const text = (c: Column) => (at[c] < 0 ? "" : (cells[at[c]] || "").trim())
      const label = text("symbol") || text("name") || text("isin")
      if (!label || /^(grand )?total/i.test(label)) continue
      pledged ||= pledgedColumns.some(n => (toNumber(cells[n]) || 0) > 0)
      const qty = toNumber(text("qty"))
      const avg = toNumber(text("avg"))
      const isin = text("isin").toUpperCase()
      const symbol = text("symbol").toUpperCase().replace(/\.(NS|BO)$/, "").replace(SERIES, "")
      if (qty === null || qty <= 0 || avg === null || avg < 0) {
        skipped++
        continue
      }
      rows.push({ label, symbol: SYMBOL.test(symbol) ? symbol : null, isin: ISIN.test(isin) ? isin : null, qty, avg_price: avg })
    }
    if (rows.length) return { rows, skipped, pledged }
  }
  return null
}

function toNumber(text: string | undefined): number | null {
  const clean = (text || "").replace(/[₹,\s]/g, "").replace(/^Rs\.?/i, "")
  if (!clean) return null
  const n = Number(clean)
  return Number.isFinite(n) ? n : null
}

/** Quoted fields, doubled quotes and both line endings. Commas, semicolons and tabs are recognised. */
export function readCsv(text: string): string[][] {
  text = text.replace(/^﻿/, "")
  const sample = text.slice(0, 5000)
  const count = (c: string) => sample.split(c).length
  const separator = [",", ";", "\t"].sort((a, b) => count(b) - count(a))[0]
  const rows: string[][] = []
  let row: string[] = []
  let field = ""
  let quoted = false
  for (let i = 0; i < text.length; i++) {
    const c = text[i]
    if (quoted) {
      if (c !== '"') field += c
      else if (text[i + 1] === '"') field += text[++i]
      else quoted = false
    } else if (c === '"' && !field) {
      quoted = true
    } else if (c === separator) {
      row.push(field)
      field = ""
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++
      rows.push([...row, field])
      row = []
      field = ""
    } else {
      field += c
    }
  }
  if (field || row.length) rows.push([...row, field])
  return rows
}

/** The cell texts of every sheet. Formats, formulas and styles are ignored. */
export function readXlsx(bytes: Uint8Array): string[][][] {
  let files: Record<string, Uint8Array>
  let tooLarge = false
  try {
    files = unzipSync(bytes, {
      filter: f => {
        if (!/^xl\/(sharedStrings|worksheets\/[^/]+)\.xml$/i.test(f.name)) return false
        if (f.originalSize <= MAX_SHEET_BYTES) return true
        tooLarge = true
        return false
      },
    })
  } catch {
    throw new ImportError("This Excel file could not be opened. It may be damaged or protected with a password.")
  }
  if (tooLarge) throw new ImportError("This Excel file is too large. Choose the holdings file only.")

  // Some programs write a prefix on every tag, as in <x:row>.
  const xml = (name: string) => strFromU8(files[name]).replace(/<(\/?)[A-Za-z0-9]+:/g, "<$1")
  const texts = (part: string) =>
    Array.from(part.replace(/<rPh\b[\s\S]*?<\/rPh>/g, "").matchAll(/<t\b[^>]*>([\s\S]*?)<\/t>/g), m => unescapeXml(m[1])).join("")

  const stringsFile = Object.keys(files).find(n => /sharedStrings/i.test(n))
  const strings = stringsFile ? Array.from(xml(stringsFile).matchAll(/<si\b[^>]*>([\s\S]*?)<\/si>/g), m => texts(m[1])) : []

  const sheets = Object.keys(files)
    .filter(n => n !== stringsFile)
    .sort((a, b) => a.localeCompare(b, "en", { numeric: true }))
  return sheets.map(name =>
    Array.from(xml(name).matchAll(/<row\b[^>]*?(?:\/>|>([\s\S]*?)<\/row>)/g), row => {
      const cells: string[] = []
      for (const [, attributes, body = ""] of (row[1] || "").matchAll(/<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g)) {
        const at = columnIndex(/\br="([A-Z]+)\d*"/.exec(attributes)?.[1]) ?? cells.length
        if (at > 500) continue
        while (cells.length < at) cells.push("")
        const type = /\bt="(\w+)"/.exec(attributes)?.[1]
        const value = /<v\b[^>]*>([\s\S]*?)<\/v>/.exec(body)?.[1] ?? ""
        cells[at] = type === "s" ? strings[Number(value)] ?? "" : type === "inlineStr" ? texts(body) : unescapeXml(value)
      }
      return cells
    }),
  )
}

/** "A" is 0, "AB" is 27. */
function columnIndex(letters: string | undefined): number | null {
  if (!letters) return null
  return Array.from(letters).reduce((n, c) => n * 26 + c.charCodeAt(0) - 64, 0) - 1
}

const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" }
function unescapeXml(text: string): string {
  return text.replace(/&(?:#(\d+)|#x([0-9a-f]+)|(\w+));/gi, (all, dec, hex, name) => {
    const code = dec ? Number(dec) : hex ? parseInt(hex, 16) : null
    if (code !== null) return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : ""
    return ENTITIES[name] ?? all
  })
}

/** The same share on two lines becomes one line with the weighted average price. */
export function mergeRows<T extends { symbol: string; qty: number; avg_price: number }>(rows: T[]): T[] {
  const merged = new Map<string, T>()
  for (const r of rows) {
    const first = merged.get(r.symbol)
    const qty = (first?.qty || 0) + r.qty
    const cost = (first ? first.qty * first.avg_price : 0) + r.qty * r.avg_price
    merged.set(r.symbol, first ? { ...first, qty, avg_price: Math.round((cost / qty) * 10_000) / 10_000 } : r)
  }
  return Array.from(merged.values())
}
