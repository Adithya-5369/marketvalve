import type { ReactNode } from "react"
import { getSafeHref } from "@/lib/safe-links"

/**
 * Renders the small part of Markdown that assistant answers use: headings,
 * lists, tables, bold, code and links. It builds React elements and never HTML
 * strings, so text from a model cannot inject markup.
 */
export function RichText({ text }: { text: string }) {
  const lines = text.replace(/\r/g, "").split("\n")
  const blocks: ReactNode[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    const key = blocks.length
    const heading = /^#{1,6}\s+(.*)/.exec(line)

    if (!line.trim()) {
      i++
    } else if (heading) {
      blocks.push(
        <p key={key} className="pt-1 font-semibold">
          {inline(heading[1])}
        </p>,
      )
      i++
    } else if (isRow(line) && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i + 1] || "") && (lines[i + 1] || "").includes("-")) {
      const head = cells(line)
      const rows: string[][] = []
      for (i += 2; i < lines.length && isRow(lines[i]); i++) rows.push(cells(lines[i]))
      blocks.push(
        <div key={key} className="overflow-x-auto rounded-md border">
          <table className="data-table">
            <thead>
              <tr>
                {head.map((c, n) => (
                  <th key={n}>{inline(c)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, n) => (
                <tr key={n}>
                  {r.map((c, m) => (
                    <td key={m}>{inline(c)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
    } else if (BULLET.test(line) || NUMBERED.test(line)) {
      const marker = BULLET.test(line) ? BULLET : NUMBERED
      const items: string[] = []
      for (; i < lines.length && marker.test(lines[i]); i++) items.push(lines[i].replace(marker, ""))
      const List = marker === BULLET ? "ul" : "ol"
      blocks.push(
        <List key={key} className={marker === BULLET ? "list-disc space-y-1 pl-5" : "list-decimal space-y-1 pl-5"}>
          {items.map((item, n) => (
            <li key={n}>{inline(item)}</li>
          ))}
        </List>,
      )
    } else {
      const paragraph: string[] = []
      for (; i < lines.length && lines[i].trim() && !startsBlock(lines[i], paragraph.length); i++) paragraph.push(lines[i])
      blocks.push(
        <p key={key} className="whitespace-pre-line">
          {inline(paragraph.join("\n"))}
        </p>,
      )
    }
  }
  return <div className="space-y-2.5 break-words text-sm leading-relaxed">{blocks}</div>
}

const BULLET = /^\s*[-*•]\s+/
const NUMBERED = /^\s*\d+[.)]\s+/
const isRow = (line: string) => line.trim().startsWith("|")
const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim())
/** Ends a paragraph where a list or heading starts. The first line always belongs to the paragraph. */
const startsBlock = (line: string, taken: number) => taken > 0 && (BULLET.test(line) || NUMBERED.test(line) || /^#{1,6}\s/.test(line) || isRow(line))

function inline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s)]+\)|https?:\/\/[^\s)\]]+)/g)
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={i}>{part.slice(2, -2)}</strong>
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code key={i} className="rounded bg-muted px-1 py-0.5 text-[0.9em]">
          {part.slice(1, -1)}
        </code>
      )
    }
    const named = /^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/.exec(part)
    const href = named ? getSafeHref(named[2]) : /^https?:\/\//.test(part) ? getSafeHref(part) : null
    if (!href) return part
    return (
      <a key={i} href={href} target="_blank" rel="noopener noreferrer" className="break-all text-primary underline underline-offset-2">
        {named ? named[1] : part}
      </a>
    )
  })
}
