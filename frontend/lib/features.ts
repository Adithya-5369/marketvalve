"use client"

import { useEffect, useState } from "react"
import { apiFetch } from "./api"

/**
 * Feature flags served by the backend (/features). The backend is the source
 * of truth; these defaults are the conservative "public" values used until
 * the response arrives or when the API is unreachable.
 */
export type FeatureFlags = {
  directional_signals: boolean
  signal_evidence: boolean
  ai_suggestions: boolean
  opportunity_radar: boolean
  restricted_data_sources: boolean
}

export type FeatureSnapshot = {
  mode: "private" | "public"
  flags: FeatureFlags
  disclaimer_short: string
  disclaimer_full: string
}

export const DISCLAIMER_SHORT =
  "AI-generated insights and market predictions are experimental and intended for informational and educational purposes only. MarketValve is not SEBI registered. Verify information independently before making investment decisions."

export const DISCLAIMER_FULL =
  "MarketValve is an experimental financial analytics and research platform intended for informational, educational and research purposes. MarketValve is not a SEBI-registered Investment Adviser or Research Analyst. AI-generated insights, predictions, technical indicators, signals and suggestions are experimental and should not be relied upon as professional investment advice. Market data may be delayed, incomplete or inaccurate. Predictions are inherently uncertain, and past performance does not guarantee future results. Investments in securities markets are subject to market risks. Users should independently verify information, conduct their own research and consult a qualified SEBI-registered financial professional before making investment decisions."

const FALLBACK: FeatureSnapshot = {
  mode: "public",
  flags: {
    directional_signals: false,
    signal_evidence: false,
    ai_suggestions: false,
    opportunity_radar: false,
    restricted_data_sources: false,
  },
  disclaimer_short: DISCLAIMER_SHORT,
  disclaimer_full: DISCLAIMER_FULL,
}

let cached: FeatureSnapshot | null = null
let inflight: Promise<FeatureSnapshot> | null = null

export function loadFeatures(): Promise<FeatureSnapshot> {
  if (cached) return Promise.resolve(cached)
  if (!inflight) {
    inflight = apiFetch("/features")
      .then(r => (r.ok ? r.json() : FALLBACK))
      .then((s: FeatureSnapshot) => {
        cached = { ...FALLBACK, ...s, flags: { ...FALLBACK.flags, ...(s?.flags || {}) } }
        return cached
      })
      .catch(() => FALLBACK)
      .finally(() => {
        inflight = null
      })
  }
  return inflight
}

/** Returns the backend's feature snapshot; `loaded` is false until it arrives. */
export function useFeatures(): FeatureSnapshot & { loaded: boolean } {
  const [snap, setSnap] = useState<FeatureSnapshot | null>(cached)
  useEffect(() => {
    let alive = true
    if (!cached) loadFeatures().then(s => alive && setSnap(s))
    return () => {
      alive = false
    }
  }, [])
  return { ...(snap || FALLBACK), loaded: snap !== null }
}
