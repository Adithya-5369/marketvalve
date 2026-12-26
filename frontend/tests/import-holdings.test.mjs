import assert from "node:assert/strict"
import { test } from "node:test"
import { strToU8, zipSync } from "fflate"
import { mergeRows, parseHoldings, readCsv } from "../lib/import-holdings.ts"

const csv = text => parseHoldings("holdings.csv", strToU8(text))

const escape = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
/** A small workbook: numbers as numbers, texts as shared strings, empty cells left out. */
function xlsx(rows, { prefix = "" } = {}) {
  const strings = []
  const p = prefix
  const sheet = rows
    .map((row, r) => {
      const cells = row.map((v, c) => {
        if (v === "") return ""
        const ref = `${String.fromCharCode(65 + c)}${r + 1}`
        if (typeof v === "number") return `<${p}c r="${ref}"><${p}v>${v}</${p}v></${p}c>`
        strings.push(v)
        return `<${p}c r="${ref}" s="1" t="s"><${p}v>${strings.length - 1}</${p}v></${p}c>`
      })
      return `<${p}row r="${r + 1}">${cells.join("")}</${p}row>`
    })
    .join("")
  return zipSync({
    "xl/worksheets/sheet1.xml": strToU8(`<${p}worksheet><${p}sheetData>${sheet}</${p}sheetData></${p}worksheet>`),
    "xl/sharedStrings.xml": strToU8(`<${p}sst>${strings.map(s => `<${p}si><${p}t xml:space="preserve">${escape(s)}</${p}t></${p}si>`).join("")}</${p}sst>`),
    "xl/styles.xml": strToU8("<styleSheet/>"),
  })
}

test("Zerodha Kite CSV", () => {
  const { rows, skipped } = csv(
    `"Instrument","Qty.","Avg. cost","LTP","Invested","Cur. val","P&L","Net chg.","Day chg."\r\n` +
      `"INFY","10","1450.5","1500","14505","15000","495","3.41","0.5"\r\n` +
      `"M&M-BE","1,200","2,900.75","3000","0","0","0","0","0"\r\n` +
      `"SOLD","0","0","10","0","0","0","0","0"\r\n`,
  )
  assert.deepEqual(rows, [
    { label: "INFY", symbol: "INFY", isin: null, qty: 10, avg_price: 1450.5 },
    { label: "M&M-BE", symbol: "M&M", isin: null, qty: 1200, avg_price: 2900.75 },
  ])
  assert.equal(skipped, 1)
})

test("Zerodha Console workbook with lines above the table and pledged shares", () => {
  const file = xlsx([
    ["", "Client ID", "AB1234"],
    [],
    ["", "Symbol", "ISIN", "Sector", "Quantity Available", "Quantity Pledged (Margin)", "Average Price"],
    ["", "BAJAJ-AUTO", "INE917I01010", "AUTO", 5, 2, 9000.123],
  ])
  const { rows, pledged } = parseHoldings("holdings.xlsx", file)
  assert.deepEqual(rows, [{ label: "BAJAJ-AUTO", symbol: "BAJAJ-AUTO", isin: "INE917I01010", qty: 5, avg_price: 9000.123 }])
  assert.equal(pledged, true)
})

for (const prefix of ["", "x:"]) {
  test(`Groww workbook, tag prefix "${prefix}"`, () => {
    const file = xlsx(
      [
        ["Name", "Somebody"],
        ["Summary"],
        ["Invested Value", 1000],
        ["Stock Name", "ISIN", "Quantity", "Average buy price", "Buy value", "Closing price"],
        ["LARSEN & TOUBRO LTD", "INE018A01030", 3, 3500, 10500, 3600],
        ["Total", "", 3, 3500],
      ],
      { prefix },
    )
    const { rows, pledged } = parseHoldings("Stocks_Holdings.xlsx", file)
    assert.deepEqual(rows, [{ label: "LARSEN & TOUBRO LTD", symbol: null, isin: "INE018A01030", qty: 3, avg_price: 3500 }])
    assert.equal(pledged, false)
  })
}

test("CSV details: byte order mark, semicolons, quoted line breaks and quotes", () => {
  assert.deepEqual(readCsv('﻿a;b\n"x;1";"say ""hi""\nthere"\n'), [
    ["a", "b"],
    ["x;1", 'say "hi"\nthere'],
  ])
})

test("files that cannot be used say why", () => {
  assert.throws(() => csv("Date,Amount\n1,2\n"), /No holdings table/)
  assert.throws(() => parseHoldings("a.xls", strToU8("\xD0\xCF")), /old Excel/)
  assert.throws(() => parseHoldings("a.pdf", strToU8("%PDF")), /PDF/)
  assert.throws(() => parseHoldings("a.xlsx", strToU8("PK broken")), /could not be opened/)
  assert.throws(() => parseHoldings("a.csv", new Uint8Array(6 * 1024 * 1024)), /5 MB/)
})

test("a table without an average price is not guessed", () => {
  assert.throws(() => csv("Symbol,Quantity\nTCS,5\n"), /average price/)
})

test("the same share on two lines gets the weighted average", () => {
  assert.deepEqual(
    mergeRows([
      { symbol: "TCS", qty: 1, avg_price: 100 },
      { symbol: "TCS", qty: 3, avg_price: 200 },
      { symbol: "INFY", qty: 2, avg_price: 50 },
    ]),
    [
      { symbol: "TCS", qty: 4, avg_price: 175 },
      { symbol: "INFY", qty: 2, avg_price: 50 },
    ],
  )
})
