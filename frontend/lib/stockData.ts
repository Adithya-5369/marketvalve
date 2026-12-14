import { apiFetch } from "./api";

export async function fetchAllStocks() {
  const res = await apiFetch(`/stocks`)
  if (!res.ok) throw new Error("Failed to fetch stocks")
  return await res.json()
}