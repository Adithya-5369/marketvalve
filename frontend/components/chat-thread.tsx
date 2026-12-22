"use client"

import { useEffect, useRef, useState } from "react"
import { ArrowUp, Square } from "lucide-react"
import type { ChatMessage, useChat } from "@/lib/chat"
import { DISCLAIMER_SHORT } from "@/lib/features"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { MarketValveLogo } from "@/components/logo"
import { RichText } from "@/components/rich-text"

type Props = { chat: ReturnType<typeof useChat>; suggestions: string[]; intro: string; autoFocus?: boolean }

/** The conversation and its input. Used by the assistant page and the drawer. */
export function ChatThread({ chat, suggestions, intro, autoFocus }: Props) {
  const { messages, busy, failed, ready } = chat
  const [draft, setDraft] = useState("")
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" })
  }, [messages.length, busy, failed])

  function submit() {
    if (!draft.trim() || busy) return
    chat.send(draft)
    setDraft("")
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-5" aria-live="polite">
        <div className="mx-auto max-w-3xl space-y-5">
          {messages.map((m, i) => (
            <Message key={i} message={m} />
          ))}
          {ready && !messages.length && (
            <div>
              <p className="max-w-[60ch] text-sm leading-relaxed text-muted-foreground">{intro}</p>
              <ul className="mt-4 divide-y rounded-lg border">
                {suggestions.map(s => (
                  <li key={s}>
                    <button type="button" onClick={() => chat.send(s)} className="w-full px-4 py-3 text-left text-sm transition-colors hover:bg-accent">
                      {s}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {busy && <Working />}
          {failed && (
            <div role="alert" className="rounded-md border border-destructive/40 px-4 py-3 text-sm">
              <p>{failed.reason}</p>
              <Button size="sm" variant="outline" className="mt-3" onClick={chat.retry}>
                Ask again
              </Button>
            </div>
          )}
          <div ref={end} />
        </div>
      </div>

      <div className="border-t px-4 pb-3 pt-3 sm:px-5">
        <form
          className="mx-auto max-w-3xl"
          onSubmit={e => {
            e.preventDefault()
            submit()
          }}
        >
          <div className="flex items-end gap-2 rounded-lg border border-input bg-card p-1.5 focus-within:border-ring">
            <textarea
              rows={1}
              autoFocus={autoFocus}
              value={draft}
              maxLength={2000}
              aria-label="Your question"
              placeholder="Ask about a stock, fund or your holdings"
              onChange={e => {
                setDraft(e.target.value)
                e.target.style.height = "auto"
                e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`
              }}
              onKeyDown={e => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault()
                  submit()
                  e.currentTarget.style.height = "auto"
                }
              }}
              className="max-h-40 min-h-9 flex-1 resize-none bg-transparent px-2 py-2 text-base leading-5 outline-none placeholder:text-muted-foreground sm:text-sm"
            />
            {busy ? (
              <Button type="button" size="icon" variant="secondary" className="h-9 w-9" aria-label="Stop" onClick={chat.stop}>
                <Square />
              </Button>
            ) : (
              <Button type="submit" size="icon" className="h-9 w-9" aria-label="Send" disabled={!draft.trim()}>
                <ArrowUp />
              </Button>
            )}
          </div>
        </form>
        <p className="mx-auto mt-2 max-w-3xl text-xs leading-snug text-muted-foreground">{DISCLAIMER_SHORT}</p>
      </div>
    </div>
  )
}

function Message({ message: m }: { message: ChatMessage }) {
  if (m.role === "user") {
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-lg bg-primary/10 px-3.5 py-2.5 text-sm leading-relaxed">{m.content}</p>
      </div>
    )
  }
  const steps = m.reasoning_steps || []
  const sources = m.sources || []
  return (
    <div className="flex gap-3">
      <MarketValveLogo className="mt-0.5 h-5 w-5 shrink-0" />
      <div className="min-w-0 flex-1">
        <RichText text={m.content} />
        {(steps.length > 0 || sources.length > 0) && (
          <details className="mt-2 text-xs text-muted-foreground">
            <summary className="cursor-pointer hover:text-foreground">
              {sources.length ? `${sources.length} source${sources.length > 1 ? "s" : ""}` : "How this was answered"}
            </summary>
            <ul className="mt-1.5 space-y-1 pl-4">
              {[...sources, ...steps].map((s, i) => (
                <li key={i} className="list-disc break-words">
                  {s}
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </div>
  )
}

/** Shows real elapsed time rather than invented progress steps. */
function Working() {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setSeconds(s => s + 1), 1000)
    return () => clearInterval(t)
  }, [])
  return (
    <div role="status" className="flex items-center gap-3 text-sm text-muted-foreground">
      <MarketValveLogo className={cn("h-5 w-5 shrink-0 animate-pulse")} />
      Looking up data{seconds >= 3 ? ` · ${seconds} s` : "…"}
    </div>
  )
}
