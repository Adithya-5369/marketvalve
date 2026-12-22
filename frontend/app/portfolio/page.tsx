import type { Metadata } from "next"
import { PortfolioView } from "@/components/views/portfolio"

export const metadata: Metadata = { title: "Portfolio" }

export default async function Page({ searchParams }: { searchParams: Promise<{ tab?: string }> }) {
  return <PortfolioView tab={(await searchParams).tab === "funds" ? "funds" : "stocks"} />
}
