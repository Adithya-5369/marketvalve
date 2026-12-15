"use client"

import { AlertTriangle } from "lucide-react"
import { DISCLAIMER_FULL, DISCLAIMER_SHORT } from "@/lib/features"
import { cn } from "@/lib/utils"

type Props = {
  /** "short" for AI answers, scanner, radar and widgets; "full" for settings and about pages. */
  variant?: "short" | "full"
  /** Extra context shown before the disclaimer, e.g. "Signals use daily bars and may be provisional." */
  note?: string
  className?: string
}

/** Owner-approved risk disclaimer. Do not edit the wording here: change lib/features.ts and backend/features.py together. */
export function RiskDisclaimer({ variant = "short", note, className }: Props) {
  return (
    <div
      role="note"
      aria-label="Risk disclaimer"
      className={cn(
        "flex gap-2 rounded-md border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs leading-relaxed text-muted-foreground",
        className,
      )}
    >
      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-500" aria-hidden />
      <p>
        {note && <span className="font-medium text-foreground">{note} </span>}
        {variant === "full" ? DISCLAIMER_FULL : DISCLAIMER_SHORT}
      </p>
    </div>
  )
}
