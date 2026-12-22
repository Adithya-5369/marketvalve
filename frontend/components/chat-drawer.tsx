"use client"

import { useEffect, useRef } from "react"
import Link from "next/link"
import { useChat } from "@/lib/chat"
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet"
import { ChatThread } from "@/components/chat-thread"

const SUGGESTIONS = ["How is Nifty doing today?", "Give me a full analysis of RELIANCE", "Compare INFY and TCS technicals", "Latest news and deals for HDFCBANK"]

/** The assistant beside the current page. `prompt` is sent as soon as the saved chat is ready. */
export default function ChatDrawer({ open, prompt, onOpenChange }: { open: boolean; prompt?: string; onOpenChange: (open: boolean) => void }) {
  const chat = useChat("chat_mini")
  const sent = useRef<string | undefined>(undefined)

  useEffect(() => {
    if (!open) sent.current = undefined
    if (!open || !prompt || !chat.ready || sent.current === prompt) return
    sent.current = prompt
    chat.send(prompt)
  }, [open, prompt, chat])

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 p-0 sm:max-w-md" aria-describedby={undefined}>
        <div className="flex h-14 shrink-0 items-center gap-4 border-b pl-4 pr-12 sm:pl-5">
          <SheetTitle className="text-sm font-semibold">Assistant</SheetTitle>
          <div className="ml-auto flex gap-4 text-xs text-muted-foreground">
            {chat.messages.length > 0 && (
              <button type="button" className="hover:text-foreground" onClick={chat.clear}>
                Clear chat
              </button>
            )}
            <Link href="/ai" className="hover:text-foreground" onClick={() => onOpenChange(false)}>
              Full page
            </Link>
          </div>
        </div>
        <ChatThread
          chat={chat}
          suggestions={SUGGESTIONS}
          intro="Ask about prices, technicals, filings or your own holdings. Answers name the data they used."
          autoFocus
        />
      </SheetContent>
    </Sheet>
  )
}
