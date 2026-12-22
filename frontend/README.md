# MarketValve frontend

Next.js 15 (App Router), React 19 and Tailwind CSS. Sign-in and user data use Firebase; everything else comes from the backend API.

## Run it

```bash
npm ci
npm run dev        # http://localhost:3000
npm run typecheck
npm run build      # fails on type errors
```

Create `.env.local` with `NEXT_PUBLIC_API_URL` and the Firebase web config (listed in the root `README.md`).

To work without a real Firebase project, start the local emulators (`tests/firestore` has the tools) and set `NEXT_PUBLIC_FIREBASE_EMULATOR=1` and `NEXT_PUBLIC_FIREBASE_PROJECT_ID=demo-marketvalve`.

## Where things are

| Path | Contents |
|---|---|
| `app/` | Routes. Each `page.tsx` sets the title and renders a view. |
| `components/views/` | One file per screen |
| `components/app-shell.tsx` | Sidebar, top bar, phone tab bar |
| `components/command-palette.tsx` | Search for any NSE stock or page (Ctrl K) |
| `components/alert-watcher.tsx` | Checks price alerts while the app is open |
| `components/charts/` | Price, index and small charts (TradingView Lightweight Charts) |
| `components/panel.tsx` | Shared panel, page header, empty, error and loading states |
| `lib/market.ts` | Types and data hooks for the API (SWR: shared cache, timed refresh) |
| `lib/user-data.ts` | Holdings, funds, watchlist and alerts stored in Firestore |
| `lib/chat.ts` | Assistant messages |
| `app/globals.css` | Colour tokens for both themes, table styles |

## Conventions

- Show the source and freshness of every price with `FreshnessTag`.
- Use the `up` and `down` colours only for price direction, together with a sign or an arrow.
- Show a missing number as "–" or an explanation, never as 0.
- Holdings store what the user entered. Current prices are always fetched, never saved.
- Put wide tables in `.table-scroll`.
