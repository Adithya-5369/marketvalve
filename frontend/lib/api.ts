import { auth } from "./firebase"

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL?.replace(/\/+$/, "") || "http://localhost:8000"

/**
 * fetch() against the MarketValve API with the signed-in user's Firebase ID
 * token attached. The backend verifies it (MV_AUTH_MODE) and uses the uid for
 * per-user rate limits.
 */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const user = auth.currentUser
  if (user) {
    try {
      headers.set("Authorization", `Bearer ${await user.getIdToken()}`)
    } catch {
      // Token refresh failed (offline). Send unauthenticated; backend decides.
    }
  }
  return fetch(`${API_BASE_URL}${path}`, { ...init, headers })
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

/** Fetches JSON, or throws an Error whose message can be shown to the user. */
export async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await apiFetch(path, init)
  } catch {
    throw new ApiError("Can't reach the MarketValve service. Check your connection and try again.", 0)
  }
  if (!res.ok) throw new ApiError(await apiErrorMessage(res), res.status)
  return res.json()
}

/** Human-readable message for a failed API response. */
export async function apiErrorMessage(res: Response): Promise<string> {
  if (res.status === 429) return "You've reached the usage limit for now. Please wait a few minutes and try again."
  try {
    const body = await res.json()
    if (typeof body?.detail === "string") return body.detail
  } catch {}
  if (res.status === 401) return "Please sign in again to continue."
  return "The MarketValve service is unavailable right now. Please try again shortly."
}
