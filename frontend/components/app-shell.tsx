"use client"

import { useEffect, useState, type ReactNode } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import dynamic from "next/dynamic"
import {
  Bell,
  Bot,
  CalendarDays,
  CandlestickChart,
  Eye,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Newspaper,
  Radar,
  ScanSearch,
  Search,
  Settings,
  Sun,
  Wallet,
  type LucideIcon,
} from "lucide-react"
import { useTheme } from "next-themes"
import { cn } from "@/lib/utils"
import { useFeatures } from "@/lib/features"
import { useMarketStatus } from "@/lib/market"
import { ASK_AI_EVENT } from "@/lib/chat"
import { useAuth } from "@/components/auth-provider"
import { AlertWatcher } from "@/components/alert-watcher"
import { CommandPalette } from "@/components/command-palette"
import { MarketValveLogo } from "@/components/logo"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet"

const ChatDrawer = dynamic(() => import("@/components/chat-drawer"), { ssr: false })

export type NavItem = { href: string; label: string; icon: LucideIcon }

const MARKET: NavItem[] = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/chart-analysis", label: "Stocks", icon: CandlestickChart },
  { href: "/scanner", label: "Scanner", icon: ScanSearch },
  { href: "/radar", label: "Radar", icon: Radar },
  { href: "/market-signals", label: "News", icon: Newspaper },
  { href: "/events", label: "Events", icon: CalendarDays },
]
const MINE: NavItem[] = [
  { href: "/portfolio", label: "Portfolio", icon: Wallet },
  { href: "/watchlist", label: "Watchlist", icon: Eye },
  { href: "/price-alerts", label: "Price alerts", icon: Bell },
]
const ASSISTANT: NavItem[] = [{ href: "/ai", label: "AI assistant", icon: Bot }]
const TAB_BAR = [MARKET[0], MARKET[1], MINE[0], MINE[1], { ...ASSISTANT[0], label: "Assistant" }]

const isActive = (href: string, pathname: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href))

/** Sidebar, top bar and mobile tabs. It stays mounted, so only the page content changes on navigation. */
export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname()
  const [searchOpen, setSearchOpen] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  const [chat, setChat] = useState<{ open: boolean; prompt?: string }>({ open: false })
  // The drawer code loads on first use and then stays mounted, so an answer survives closing it.
  const [chatUsed, setChatUsed] = useState(false)
  const onChatPage = pathname === "/ai"

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const typing = (e.target as HTMLElement)?.closest?.("input, textarea, select, [contenteditable]")
      if ((e.key.toLowerCase() === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !typing)) {
        e.preventDefault()
        setSearchOpen(open => !open)
      }
    }
    function onAsk(e: Event) {
      setChatUsed(true)
      setChat({ open: true, prompt: (e as CustomEvent<string>).detail })
    }
    window.addEventListener("keydown", onKey)
    window.addEventListener(ASK_AI_EVENT, onAsk)
    return () => {
      window.removeEventListener("keydown", onKey)
      window.removeEventListener(ASK_AI_EVENT, onAsk)
    }
  }, [])

  useEffect(() => setMenuOpen(false), [pathname])

  return (
    <div className="min-h-dvh lg:pl-56">
      <a href="#content" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-card focus:px-3 focus:py-2">
        Skip to content
      </a>

      <aside className="fixed inset-y-0 left-0 z-30 hidden w-56 border-r bg-card lg:block">
        <Navigation pathname={pathname} />
      </aside>

      <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b bg-background px-3 sm:px-5">
        <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu" onClick={() => setMenuOpen(true)}>
          <Menu />
        </Button>
        <button
          type="button"
          onClick={() => setSearchOpen(true)}
          className="flex h-9 min-w-0 flex-1 items-center gap-2 rounded-md border border-input bg-card px-3 text-sm text-muted-foreground transition-colors hover:border-ring sm:max-w-sm"
        >
          <Search className="h-4 w-4 shrink-0" aria-hidden />
          <span className="truncate">Search stocks and pages</span>
          <kbd className="ml-auto hidden rounded border px-1.5 font-sans text-xs sm:block">Ctrl K</kbd>
        </button>
        <div className="ml-auto flex items-center gap-1 sm:gap-2">
          <MarketState />
          {!onChatPage && (
            <Button
              variant="outline"
              size="sm"
              className="hidden sm:inline-flex"
              onClick={() => {
                setChatUsed(true)
                setChat({ open: true })
              }}
            >
              <Bot /> Ask AI
            </Button>
          )}
          <ThemeToggle />
          <AccountMenu />
        </div>
      </header>

      <main id="content" className="mx-auto w-full max-w-[1400px] px-3 pb-24 pt-5 sm:px-5 lg:pb-10">
        {children}
      </main>

      <nav aria-label="Main sections" className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t bg-card pb-[env(safe-area-inset-bottom)] lg:hidden">
        {TAB_BAR.map(({ href, label, icon: Icon }) => {
          const active = isActive(href, pathname)
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn("flex h-14 flex-col items-center justify-center gap-1 text-[11px]", active ? "font-medium text-primary" : "text-muted-foreground")}
            >
              <Icon className="h-5 w-5" aria-hidden />
              {label}
            </Link>
          )
        })}
      </nav>

      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetContent side="left" className="w-64 bg-card p-0" aria-describedby={undefined}>
          <SheetTitle className="sr-only">Menu</SheetTitle>
          <Navigation pathname={pathname} />
        </SheetContent>
      </Sheet>
      <CommandPalette open={searchOpen} onOpenChange={setSearchOpen} pages={[...MARKET, ...MINE, ...ASSISTANT, SETTINGS]} />
      {chatUsed && !onChatPage && (
        <ChatDrawer open={chat.open} prompt={chat.prompt} onOpenChange={open => setChat({ open })} />
      )}
      <AlertWatcher />
    </div>
  )
}

const SETTINGS: NavItem = { href: "/settings", label: "Settings", icon: Settings }

function Navigation({ pathname }: { pathname: string }) {
  const { flags, loaded } = useFeatures()
  const market = MARKET.filter(i => i.href !== "/radar" || !loaded || flags.opportunity_radar)
  return (
    <div className="flex h-full flex-col p-3">
      <Link href="/" className="mb-4 flex h-9 items-center gap-2 px-2 text-[15px] font-semibold tracking-tight">
        <MarketValveLogo className="h-6 w-6" /> MarketValve
      </Link>
      <nav aria-label="Main" className="flex flex-1 flex-col gap-5">
        <NavGroup items={market} pathname={pathname} />
        <NavGroup items={MINE} pathname={pathname} />
        <NavGroup items={ASSISTANT} pathname={pathname} />
        <div className="mt-auto">
          <NavGroup items={[SETTINGS]} pathname={pathname} />
        </div>
      </nav>
    </div>
  )
}

function NavGroup({ items, pathname }: { items: NavItem[]; pathname: string }) {
  return (
    <ul className="space-y-0.5">
      {items.map(({ href, label, icon: Icon }) => {
        const active = isActive(href, pathname)
        return (
          <li key={href}>
            <Link
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex h-9 items-center gap-2.5 rounded-md px-2 text-sm transition-colors",
                active ? "bg-primary/10 font-medium text-primary" : "text-muted-foreground hover:bg-accent hover:text-foreground",
              )}
            >
              <Icon className="h-4 w-4" aria-hidden />
              {label}
            </Link>
          </li>
        )
      })}
    </ul>
  )
}

function MarketState() {
  const { data } = useMarketStatus()
  if (!data) return null
  return (
    <span className="hidden items-center gap-1.5 whitespace-nowrap px-1 text-xs text-muted-foreground md:flex" title={data.reason || undefined}>
      <span aria-hidden className={cn("h-1.5 w-1.5 rounded-full", data.is_open ? "bg-up" : "bg-muted-foreground")} />
      Market {data.status.toLowerCase()}
    </span>
  )
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme()
  const dark = resolvedTheme === "dark"
  return (
    <Button variant="ghost" size="icon" aria-label={dark ? "Use light theme" : "Use dark theme"} onClick={() => setTheme(dark ? "light" : "dark")}>
      {dark ? <Sun /> : <Moon />}
    </Button>
  )
}

function AccountMenu() {
  const { user, logout } = useAuth()
  const name = user?.displayName || user?.email || "Account"
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label="Account menu"
        className="flex h-8 w-8 shrink-0 items-center justify-center overflow-hidden rounded-full bg-secondary text-sm font-medium uppercase"
      >
        {user?.photoURL ? <img src={user.photoURL} alt="" referrerPolicy="no-referrer" className="h-full w-full object-cover" /> : name[0]}
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel className="truncate font-normal text-muted-foreground">{name}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild>
          <Link href="/settings">
            <Settings className="mr-2 h-4 w-4" /> Settings
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={logout}>
          <LogOut className="mr-2 h-4 w-4" /> Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
