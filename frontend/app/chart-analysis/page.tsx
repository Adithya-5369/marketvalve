import type { Metadata } from "next"
import { StockView } from "@/components/views/stock"

export const metadata: Metadata = { title: "Stocks" }

export default async function Page({ searchParams }: { searchParams: Promise<{ stock?: string }> }) {
  return <StockView stock={(await searchParams).stock} />
}
