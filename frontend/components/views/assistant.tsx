"use client"

import { useChat } from "@/lib/chat"
import { ChatThread } from "@/components/chat-thread"
import { Button } from "@/components/ui/button"

const SUGGESTIONS = [
  "How is Nifty doing today?",
  "Give me a full analysis of RELIANCE",
  "How exposed is my portfolio to banks?",
  "Compare INFY and TCS technicals",
  "Latest deals and filings for HDFCBANK",
]

export function AssistantView() {
  const chat = useChat("chat_main")
  return (
    // Fills the space between the top bar and the mobile tabs, so only the messages scroll.
    <div className="-mx-3 -mb-24 -mt-5 flex h-[calc(100dvh-7rem)] flex-col sm:-mx-5 lg:-mb-10 lg:h-[calc(100dvh-3.5rem)]">
      <div className="flex h-12 shrink-0 items-center justify-between border-b px-4 sm:px-5">
        <h1 className="text-sm font-semibold">AI assistant</h1>
        {chat.messages.length > 0 && (
          <Button variant="ghost" size="sm" onClick={chat.clear}>
            New chat
          </Button>
        )}
      </div>
      <ChatThread
        chat={chat}
        suggestions={SUGGESTIONS}
        intro="Ask about NSE stocks, mutual funds, the market or your own holdings. Prices and indicators come from data tools, and each answer lists its sources."
        autoFocus
      />
    </div>
  )
}
