import { TriangleAlert } from "lucide-react"
import { DISCLAIMER_FULL, DISCLAIMER_SHORT } from "@/lib/features"
import { cn } from "@/lib/utils"

type Props = {
  /** "short" for AI answers, scanner, radar and widgets; "full" for settings and about pages. */
  variant?: "short" | "full"
  className?: string
}

/** Owner-approved risk disclaimer. Do not edit the wording here: change lib/features.ts and backend/features.py together. */
export function RiskDisclaimer({ variant = "short", className }: Props) {
  return (
    <div role="note" aria-label="Risk disclaimer" className={cn("flex gap-2 text-xs leading-relaxed text-muted-foreground", className)}>
      <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" aria-hidden />
      <p className="max-w-[90ch]">{variant === "full" ? DISCLAIMER_FULL : DISCLAIMER_SHORT}</p>
    </div>
  )
}
