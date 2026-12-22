import Link from "next/link"
import { Button } from "@/components/ui/button"
import { EmptyState } from "@/components/panel"

export default function NotFound() {
  return (
    <EmptyState
      title="This page does not exist"
      action={
        <Button asChild size="sm">
          <Link href="/">Go to the overview</Link>
        </Button>
      }
    >
      The address may be old or mistyped.
    </EmptyState>
  )
}
