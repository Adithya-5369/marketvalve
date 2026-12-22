"use client"

import { useEffect, useState, type FormEvent, type ReactNode } from "react"
import { updateProfile } from "firebase/auth"
import { useTheme } from "next-themes"
import { toast } from "sonner"
import { useFeatures } from "@/lib/features"
import { useAuth } from "@/components/auth-provider"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { PageHeader, Panel, Segmented } from "@/components/panel"
import { RiskDisclaimer } from "@/components/risk-disclaimer"

export function SettingsView() {
  const { user, logout } = useAuth()
  const { theme, setTheme } = useTheme()
  const features = useFeatures()
  const [name, setName] = useState(user?.displayName || "")
  const [saving, setSaving] = useState(false)
  const [mounted, setMounted] = useState(false)
  useEffect(() => setMounted(true), []) // the saved theme is only known in the browser

  async function saveName(e: FormEvent) {
    e.preventDefault()
    if (!user || !name.trim()) return
    setSaving(true)
    try {
      await updateProfile(user, { displayName: name.trim() })
      toast("Name saved")
    } catch {
      toast.error("Your name could not be saved. Check your connection and try again.")
    } finally {
      setSaving(false)
    }
  }

  function clearLocalCopy() {
    Object.keys(localStorage)
      .filter(k => k.startsWith("mv_"))
      .forEach(k => localStorage.removeItem(k))
    window.location.reload()
  }

  return (
    <div className="max-w-3xl">
      <PageHeader title="Settings" />
      <Panel flush className="divide-y">
        <Setting id="name" title="Display name" hint={user?.email || ""}>
          <form onSubmit={saveName} className="flex gap-2">
            <Input id="name" value={name} onChange={e => setName(e.target.value)} maxLength={60} className="w-full sm:w-52" />
            <Button type="submit" variant="outline" disabled={saving || !name.trim() || name.trim() === user?.displayName}>
              Save
            </Button>
          </form>
        </Setting>
        <Setting title="Theme">
          <Segmented
            label="Theme"
            value={mounted ? theme || "system" : "system"}
            onChange={setTheme}
            options={[
              { value: "light", label: "Light" },
              { value: "dark", label: "Dark" },
              { value: "system", label: "Same as device" },
            ]}
          />
        </Setting>
        <Setting title="Saved data" hint="Holdings, watchlist, alerts and chats are stored in your account, with a copy on this device for speed. Clearing the copy loads everything from your account again.">
          <Button variant="outline" size="sm" onClick={clearLocalCopy}>
            Clear this device&apos;s copy
          </Button>
        </Setting>
        <Setting title="Sign out" hint="Also removes your data from this device.">
          <Button variant="outline" size="sm" onClick={logout}>
            Sign out
          </Button>
        </Setting>
      </Panel>

      <h2 className="mb-2 mt-8 text-sm font-semibold">Data and risk</h2>
      <div className="space-y-3 text-sm text-muted-foreground">
        <p className="max-w-[75ch]">
          Prices come from NSE and Yahoo Finance and can be delayed; every screen says which. Fund NAVs come from AMFI through mfapi.in. Charts by{" "}
          <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer" className="text-primary hover:underline">
            TradingView
          </a>{" "}
          Lightweight Charts.
        </p>
        {features.loaded && (
          <p>{features.mode === "private" ? "Experimental features are on: this is a private deployment." : "Experimental features are off in this deployment."}</p>
        )}
        <RiskDisclaimer variant="full" />
      </div>
    </div>
  )
}

function Setting({ id, title, hint, children }: { id?: string; title: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3 px-4 py-4">
      <div className="min-w-0 flex-1 basis-60">
        {id ? (
          <label htmlFor={id} className="text-sm font-medium">
            {title}
          </label>
        ) : (
          <p className="text-sm font-medium">{title}</p>
        )}
        {hint && <p className="mt-0.5 max-w-[52ch] text-sm text-muted-foreground">{hint}</p>}
      </div>
      {children}
    </div>
  )
}
