"use client"

import { useEffect, useState } from "react"

/** Coming back within this time counts as the same visit. */
const SAME_VISIT = 30 * 60_000

type Visit = { seen: string; since: string | null }

/**
 * When the user last looked at My Day before this visit, or null the first time.
 * undefined until it is read. Reloading the page does not start a new visit, so
 * "new" marks stay until the user has been away. Kept on this device only.
 */
export function useLastVisit(uid: string | undefined): string | null | undefined {
  const [since, setSince] = useState<string | null | undefined>(undefined)

  useEffect(() => {
    if (!uid) return
    const key = `mv_${uid}_last_visit`

    const read = (): Visit | null => {
      try {
        const v = JSON.parse(localStorage.getItem(key) || "null")
        return v && Number.isFinite(Date.parse(v.seen)) ? v : null
      } catch {
        return null
      }
    }
    const write = (v: Visit) => {
      try {
        localStorage.setItem(key, JSON.stringify(v))
      } catch {
        // Storage is full or blocked: the marks are then missing, nothing else.
      }
    }
    const arrive = () => {
      const last = read()
      const away = last ? Date.now() - Date.parse(last.seen) : 0
      const next = last && away > SAME_VISIT ? last.seen : last?.since ?? null
      write({ seen: new Date().toISOString(), since: next })
      setSince(next)
    }
    const leave = () => {
      const last = read()
      if (last) write({ ...last, seen: new Date().toISOString() })
    }
    const onVisibility = () => (document.visibilityState === "visible" ? arrive() : leave())

    arrive()
    document.addEventListener("visibilitychange", onVisibility)
    return () => {
      document.removeEventListener("visibilitychange", onVisibility)
      leave()
    }
  }, [uid])

  return since
}
