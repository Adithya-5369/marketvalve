/** Number and date formatting for Indian markets. A missing value is always "–", never 0. */

export const DASH = "–"

type Maybe = number | null | undefined
const known = (v: Maybe): v is number => typeof v === "number" && Number.isFinite(v)

const twoDecimals = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const whole = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 })
const upToThree = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 3 })

/** Index points and other plain numbers: 25,416.45 */
export const formatNumber = (v: Maybe) => (known(v) ? twoDecimals.format(v) : DASH)

/** Share quantities and fund units: 12 or 10.523 */
export const formatQty = (v: Maybe) => (known(v) ? upToThree.format(v) : DASH)

/** A price per share or unit: ₹1,231.10 */
export const formatPrice = (v: Maybe) => (known(v) ? `₹${twoDecimals.format(v)}` : DASH)

/** A money total without paise: ₹1,23,456 */
export const formatMoney = (v: Maybe) => (known(v) ? `${v < 0 ? "−" : ""}₹${whole.format(Math.abs(v))}` : DASH)

/** A gain or loss with its sign: +₹1,234 */
export const formatSignedMoney = (v: Maybe) =>
  known(v) ? `${v > 0 ? "+" : v < 0 ? "−" : ""}₹${whole.format(Math.abs(v))}` : DASH

export const formatSigned = (v: Maybe) =>
  known(v) ? `${v > 0 ? "+" : v < 0 ? "−" : ""}${twoDecimals.format(Math.abs(v))}` : DASH

export const formatPct = (v: Maybe) => (known(v) ? `${formatSigned(v)}%` : DASH)

/** Large counts in Indian units: 34.85 L, 1.20 Cr */
export function formatCompact(v: Maybe): string {
  if (!known(v)) return DASH
  if (Math.abs(v) >= 1e7) return `${twoDecimals.format(v / 1e7)} Cr`
  if (Math.abs(v) >= 1e5) return `${twoDecimals.format(v / 1e5)} L`
  return whole.format(v)
}

export const directionClass = (v: Maybe) =>
  !known(v) || v === 0 ? "text-muted-foreground" : v > 0 ? "text-up" : "text-down"

/** "5 min ago", "3 h ago", or a date. Returns "" when the date cannot be read. */
export function timeAgo(value: string | null | undefined): string {
  if (value && /^\d{4}-\d{2}-\d{2}$/.test(value)) return formatDay(value) // a day without a time
  const then = value ? new Date(value).getTime() : NaN
  if (!Number.isFinite(then)) return ""
  const minutes = Math.round((Date.now() - then) / 60_000)
  if (minutes < 1) return "just now"
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 24 * 60) return `${Math.round(minutes / 60)} h ago`
  return new Date(then).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })
}

/** "2026-12-22" to "22 Dec 2026", without shifting the day across time zones. */
export function formatDay(value: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(value || "")
  if (!m) return value || DASH
  return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  })
}
