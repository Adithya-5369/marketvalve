import { redirect } from "next/navigation"

/** Old address, kept for bookmarks. */
export default function Page() {
  redirect("/portfolio?tab=funds")
}
