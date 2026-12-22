"use client"

import { createContext, useContext, useEffect, useState, type ReactNode } from "react"
import { useRouter } from "next/navigation"
import { onAuthStateChanged, signOut, type User } from "firebase/auth"
import { useSWRConfig } from "swr"
import { auth } from "@/lib/firebase"
import { LoginScreen } from "@/components/login-screen"
import { MarketValveLogo } from "@/components/logo"

type AuthContextType = { user: User | null; logout: () => Promise<void> }

const AuthContext = createContext<AuthContextType>({ user: null, logout: async () => {} })

export const useAuth = () => useContext(AuthContext)

/** Shows the app to signed-in users and the login screen to everyone else. */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const { mutate } = useSWRConfig()
  const router = useRouter()

  useEffect(
    () =>
      onAuthStateChanged(auth, next => {
        setUser(next)
        setLoading(false)
      }),
    [],
  )

  async function logout() {
    await signOut(auth)
    // Leave nothing of this user on a shared computer.
    Object.keys(localStorage)
      .filter(k => k.startsWith("mv_"))
      .forEach(k => localStorage.removeItem(k))
    await mutate(key => Array.isArray(key) && key[0] === "user-list", undefined, { revalidate: false })
    router.push("/")
  }

  if (loading) {
    return (
      <div className="flex h-dvh items-center justify-center" role="status" aria-label="Loading MarketValve">
        <MarketValveLogo className="h-12 w-12 animate-pulse" />
      </div>
    )
  }
  if (!user) return <LoginScreen />
  return <AuthContext.Provider value={{ user, logout }}>{children}</AuthContext.Provider>
}
