import type { Metadata } from "next"
import { NewsView } from "@/components/views/news"

export const metadata: Metadata = { title: "News" }

export default async function Page({ searchParams }: { searchParams: Promise<{ stock?: string }> }) {
  return <NewsView stock={(await searchParams).stock} />
}
