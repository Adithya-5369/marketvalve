import type { Metadata } from "next"
import { RadarView } from "@/components/views/radar"

export const metadata: Metadata = { title: "Radar" }

export default async function Page({ searchParams }: { searchParams: Promise<{ stock?: string }> }) {
  return <RadarView stock={(await searchParams).stock} />
}
