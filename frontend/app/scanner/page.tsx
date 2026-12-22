import type { Metadata } from "next"
import { ScannerView } from "@/components/views/scanner"

export const metadata: Metadata = { title: "Scanner" }

export default function Page() {
  return <ScannerView />
}
