"use client"

import { useEffect, useRef, useState } from "react"
import { apiJson } from "./api"
import { useFundHoldings, useStockHoldings, useUserList } from "./user-data"

export type ChatMessage = {
  role: "user" | "assistant"
  content: string
  sources?: string[]
  reasoning_steps?: string[]
  tools_used?: number
}
export type ChatReply = { response?: string; sources?: string[]; reasoning_steps?: string[]; tools_used?: number; error?: string }

const MAX_SAVED_MESSAGES = 100
const MAX_CONTEXT_MESSAGES = 10
const MAX_CONTEXT_CHARS = 8000 // limit of the /chat endpoint per message

export const ASK_AI_EVENT = "marketvalve-ask-ai"

/** Opens the assistant from anywhere in the app and sends it a question. */
export const askAI = (prompt: string) => window.dispatchEvent(new CustomEvent(ASK_AI_EVENT, { detail: prompt }))

/** One saved conversation. `name` is its document: "chat_main" (AI page) or "chat_mini" (drawer). */
export function useChat(name: "chat_main" | "chat_mini") {
  const { items: messages, ready, update } = useUserList<ChatMessage>(name)
  const { items: stocks } = useStockHoldings()
  const { items: funds } = useFundHoldings()
  const [busy, setBusy] = useState(false)
  const [failed, setFailed] = useState<{ question: string; reason: string } | null>(null)
  const request = useRef<AbortController | null>(null)

  useEffect(() => () => request.current?.abort(), [])

  async function ask(question: string, history: ChatMessage[]) {
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setFailed(null)
    try {
      const reply = await apiJson<ChatReply>("/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          message: question,
          history: history.slice(-MAX_CONTEXT_MESSAGES).map(m => ({ role: m.role, content: m.content.slice(0, MAX_CONTEXT_CHARS) })),
          portfolio: [
            ...stocks.map(h => ({ ...h, type: "stock" })),
            ...funds.map(m => ({ symbol: m.scheme_name, units: m.units, avg_price: m.avg_price, type: "mutual_fund" })),
          ].slice(0, 100),
        }),
      })
      if (controller.signal.aborted) return
      const answer: ChatMessage = {
        role: "assistant",
        content: reply.response?.trim() || "I couldn't produce an answer from the available data. Please rephrase or try again.",
        sources: reply.sources || [],
        reasoning_steps: reply.reasoning_steps || [],
        tools_used: reply.tools_used || 0,
      }
      void update(all => [...all, answer].slice(-MAX_SAVED_MESSAGES))
    } catch (e: any) {
      if (!controller.signal.aborted) setFailed({ question, reason: e?.message || "The assistant is unavailable right now." })
    } finally {
      if (request.current === controller) {
        request.current = null
        setBusy(false)
      }
    }
  }

  function send(text: string) {
    const question = text.trim()
    if (!question || busy) return
    void update(all => [...all, { role: "user" as const, content: question }].slice(-MAX_SAVED_MESSAGES))
    void ask(question, messages)
  }

  function stop() {
    request.current?.abort()
    request.current = null
    setBusy(false)
  }

  return {
    messages,
    ready,
    busy,
    failed,
    send,
    stop,
    /** Asks the last question again; it is already in the conversation. */
    retry: () => failed && ask(failed.question, messages.slice(0, -1)),
    clear: () => {
      stop()
      setFailed(null)
      void update(() => [])
    },
  }
}
