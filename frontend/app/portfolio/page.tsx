import type { Metadata } from "next"
import { PortfolioView, type PortfolioTab } from "@/components/views/portfolio"

export const metadata: Metadata = { title: "Portfolio" }

export default async function Page({ searchParams }: { searchParams: Promise<{ tab?: string }> }) {
  const tab = (await searchParams).tab
  return <PortfolioView tab={tab === "funds" || tab === "check" ? tab : "stocks"} />
}
