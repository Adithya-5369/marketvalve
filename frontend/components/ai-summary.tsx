"use client"

import useSWR from "swr"
import { apiJson } from "@/lib/api"
import type { ChatReply } from "@/lib/chat"
import { ErrorState, Panel } from "@/components/panel"
import { RichText } from "@/components/rich-text"
import { RiskDisclaimer } from "@/components/risk-disclaimer"
import { Skeleton } from "@/components/ui/skeleton"

/**
 * Each summary spends model quota, so one per stock is kept until the page is
 * reloaded, and a failure is only repeated when the user asks for it.
 */
function useStockSummary(symbol: string) {
  return useSWR<ChatReply, Error>(
    ["ai-summary", symbol],
    async () => {
      const reply = await apiJson<ChatReply>("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: `Technical analysis of ${symbol}` }),
      })
      if (reply.error || !reply.response?.trim()) throw new Error(reply.response || "The summary is unavailable right now.")
      return reply
    },
    { revalidateIfStale: false, revalidateOnFocus: false, revalidateOnReconnect: false, shouldRetryOnError: false },
  )
}

/** The assistant's reading of the chart, loaded with the stock page. */
export function AISummary({ symbol }: { symbol: string }) {
  const { data, error, isValidating, mutate } = useStockSummary(symbol)
  return (
    <Panel title="AI summary">
      <div aria-live="polite">
        {data ? (
          <div className="max-w-[75ch]">
            <RichText text={data.response || ""} />
          </div>
        ) : error && !isValidating ? (
          <ErrorState error={error} onRetry={() => mutate()} />
        ) : (
          <div role="status" aria-label="Writing the summary" className="space-y-2.5">
            <Skeleton className="h-4 w-full max-w-[60ch]" />
            <Skeleton className="h-4 w-full max-w-[52ch]" />
            <Skeleton className="h-4 w-full max-w-[56ch]" />
            <Skeleton className="h-4 w-full max-w-[40ch]" />
          </div>
        )}
      </div>
      <RiskDisclaimer className="mt-4" />
    </Panel>
  )
}
