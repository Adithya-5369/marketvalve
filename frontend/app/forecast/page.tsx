import { notFound } from "next/navigation"

// Disabled in MarketValve 2.0: this template page rendered hardcoded sample
// financial data. The original component is kept under components/ for
// rework on real data (see docs/ROADMAP.md).
export default function Page() {
  notFound()
}
