/** Returns the URL only when it is http(s), so feed or model text can never produce a script link. */
export function getSafeHref(value: string | null | undefined): string | null {
  if (!value) return null
  try {
    const parsed = new URL(value)
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null
  } catch {
    return null
  }
}
