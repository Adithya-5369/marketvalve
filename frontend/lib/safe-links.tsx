export function getSafeHref(value: string): string | null {
  try {
    const parsed = new URL(value)
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null
  } catch {
    return null
  }
}

export function renderTextWithSafeLinks(text: string, linkClassName: string) {
  const urlRegex = /(https?:\/\/[^\s)]+)/g
  const urlTestRegex = /^https?:\/\/[^\s)]+$/
  const parts = text.split(urlRegex)

  return parts.map((part, i) => {
    if (!urlTestRegex.test(part)) return <span key={i}>{part}</span>
    const safeHref = getSafeHref(part)
    return safeHref ? (
      <a key={i} href={safeHref} target="_blank" rel="noopener noreferrer" className={linkClassName}>
        {part}
      </a>
    ) : (<span key={i}>{part}</span>)
  })
}
