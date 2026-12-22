import type { Metadata } from "next"
import { PriceAlertsView } from "@/components/views/price-alerts"

export const metadata: Metadata = { title: "Price alerts" }

export default async function Page({ searchParams }: { searchParams: Promise<{ stock?: string }> }) {
  return <PriceAlertsView stock={(await searchParams).stock} />
}
