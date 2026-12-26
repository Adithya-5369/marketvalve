"""What happened to a user's own stocks, and what lies around one stock's move.

Everything here is a lookup and a ranking rule. No AI model is called, nothing
is predicted, and a listed event is never claimed to have caused a move.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import features
from marketdata import calc, companies, disclosures, news as headlines, service
from marketdata.companies import names_company
from tools import opportunity_radar as radar

BIG_MOVE_PCT = 3.0       # a move worth showing even without any news
SMALL_MOVE_PCT = 1.0     # below this a move needs no explanation
EVENT_SOON_DAYS = 5      # reaches past a weekend
MAX_ITEMS = 5            # per stock
NEWS_PER_STOCK = 2
# Lists that name many companies say little about any one of them.
_ROUNDUP = re.compile(r"\b\d+ (?:others|more|other stocks)\b|full list|stock picks|stocks to (?:watch|buy)", re.IGNORECASE)

_SCORE = {"filing:important": 4, "deal": 3, "event": 2, "news": 2, "filing:normal": 1}

_INDUSTRY_INDEX = (("Banks", "Bank"), ("Auto", "Auto"), ("Steel", "Metal"), ("Aluminum", "Metal"), ("Copper", "Metal"),
                   ("Metals", "Metal"))
_SECTOR_INDEX = {"Technology": "IT", "Healthcare": "Pharma", "Consumer Defensive": "FMCG", "Energy": "Energy",
                 "Utilities": "Energy", "Real Estate": "Realty"}


def _filing_item(f: dict) -> dict:
    return {"id": f["id"], "kind": "filing", "at": f["at"].isoformat(), "title": f["title"], "detail": f["detail"],
            "link": f["link"], "source": "NSE", "importance": f["importance"]}


def _deal_items(deals: list[tuple[date, dict]]) -> list[dict]:
    """One item per trade: NSE lists the buyer and the seller of the same block on two lines."""
    trades: dict[tuple, dict[str, list[str]]] = {}
    for day, d in deals:
        sides = trades.setdefault((d["symbol"], day, d["type"], d.get("qty"), d.get("price")), {"BUY": [], "SELL": []})
        sides[d["side"]].append(str(d["client"]))
    out = []
    for (symbol, day, kind, qty, price), sides in trades.items():
        who = " and ".join(f"{', '.join(dict.fromkeys(names))} {verb}"
                           for names, verb in ((sides["BUY"], "bought"), (sides["SELL"], "sold")) if names)
        amount = f"{qty:,.0f} shares" if qty else "shares"
        at = f" at ₹{price:,.2f}" if price else ""
        out.append({"id": f"deal:{symbol}:{day}:{kind}:{who}:{qty}", "kind": "deal", "at": day.isoformat(),
                    "title": f"{kind} deal", "detail": f"{who} {amount}{at}.", "link": None,
                    "source": "NSE", "importance": "important"})
    return out


def _event_item(e: dict) -> dict:
    return {"id": e["id"], "kind": "event", "at": e["date"].isoformat(), "title": e["title"], "detail": e["detail"],
            "link": None, "source": "NSE", "importance": "important"}


def _news_item(a: dict) -> dict:
    return {"id": f"news:{a['link'] or a['title']}", "kind": "news", "at": a["date"], "title": a["title"], "detail": "",
            "link": a["link"], "source": a["source"], "importance": "normal"}


def _parse_iso(text: str) -> datetime | None:
    try:
        at = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return at if at.tzinfo else at.replace(tzinfo=calc.IST)


def _deals() -> list[tuple[date, dict]]:
    if not features.enabled("opportunity_radar"):
        return []
    dated = ((calc.parse_nse_timestamp(d.get("date")), d) for d in radar.fetch_deals(""))
    return [(at.date(), d) for at, d in dated if at]


def _news() -> tuple[list[tuple[datetime, dict]], bool]:
    """(dated headlines, whether every news source answered)."""
    articles, missing = headlines.latest()
    dated = ((_parse_iso(a["date"]), a) for a in articles)
    return [(at, a) for at, a in dated if at and not _ROUNDUP.search(a["title"])], not missing


def _score(item: dict) -> int:
    return _SCORE.get(f"{item['kind']}:{item['importance']}", _SCORE.get(item["kind"], 0))


def build(symbols: list[str], since: datetime | None = None) -> dict:
    """The user's stocks, most important first, since the last session began or since they last looked."""
    now = calc.now_ist()
    symbols = list(dict.fromkeys(symbols))
    quotes = service.get_quotes(symbols) if symbols else {}
    filings, filings_ok = disclosures.recent_filings() if symbols else ([], True)
    events, events_ok = disclosures.company_events() if symbols else ([], True)
    deals = _deals() if symbols else []
    news, news_ok = _news() if symbols else ([], True)

    sessions = [q.session_date for q in quotes.values() if q.session_date]
    session = date.fromisoformat(max(sessions)) if sessions else now.date()
    start = disclosures.session_window(session)[0]
    if since:
        start = min(start, since)
    start = max(start, now - timedelta(days=disclosures.FILING_DAYS))
    soon = now.date() + timedelta(days=EVENT_SOON_DAYS)

    wanted = set(symbols)
    items: dict[str, list[dict]] = {s: [] for s in symbols}
    for f in filings:
        if f["symbol"] in wanted and f["at"] >= start and f["importance"] != "routine":
            items[f["symbol"]].append(_filing_item(f))
    for s in {d["symbol"] for _, d in deals} & wanted:
        items[s] += _deal_items([(day, d) for day, d in deals if d["symbol"] == s and day >= max(start.date(), session)])
    for e in events:
        if e["symbol"] in wanted and now.date() <= e["date"] <= soon:
            items[e["symbol"]].append(_event_item(e))
    recent = [a for at, a in news if at >= start]
    for s in symbols:
        about = [a for a in recent if names_company(a["title"], s, companies.name_of(s))]
        items[s] += [_news_item(a) for a in about[:NEWS_PER_STOCK]]

    stocks, quiet = [], []
    for s in symbols:
        q = quotes.get(s)
        change = q.change_pct if q else None
        big = change is not None and abs(change) >= BIG_MOVE_PCT
        if not items[s] and not big:
            if q:
                quiet.append(s)
            continue
        for item in items[s]:
            at = _parse_iso(item["at"]) if item["kind"] in ("filing", "news") else None
            item["is_new"] = bool(since and at and at > since)
        ranked = sorted(sorted(items[s], key=lambda i: i["at"], reverse=True), key=_score, reverse=True)
        stocks.append({
            "symbol": s, "name": companies.name_of(s), "change_pct": change, "last_price": q.last_price if q else None,
            "freshness": q.freshness.value if q else "unavailable", "source": q.source if q else None,
            "items": ranked[:MAX_ITEMS], "more": max(0, len(ranked) - MAX_ITEMS),
            "_rank": (max([_score(i) for i in ranked], default=0) + (3 if big else 0), abs(change or 0)),
        })
    stocks.sort(key=lambda row: row.pop("_rank"), reverse=True)
    return {
        "generated_at": now.isoformat(), "from": start.isoformat(), "session_date": session.isoformat() if sessions else None,
        "stocks": stocks, "quiet": quiet, "unpriced": [s for s in symbols if s not in quotes],
        "gaps": [name for name, ok in (("filings", filings_ok), ("events", events_ok), ("news", news_ok)) if not ok],
    }


def sector_index(profile: dict | None) -> str | None:
    """The sector index on the overview page that a company belongs to, if any."""
    if not profile:
        return None
    industry = profile.get("industry") or ""
    return next((index for word, index in _INDUSTRY_INDEX if industry.startswith(word)),
                _SECTOR_INDEX.get(profile.get("sector") or ""))


def _shared(change: float | None, reference: float | None) -> bool:
    """The reference moved the same way by at least half as much."""
    return bool(change and reference and change * reference > 0 and abs(reference) >= abs(change) / 2)


def why(symbol: str) -> dict:
    """What was published around the latest session's move of one stock."""
    quote = service.get_quote(symbol)
    now = calc.now_ist()
    gaps = []

    previous = None
    volume_ratio = None
    session = date.fromisoformat(quote.session_date) if quote.session_date else now.date()
    try:
        df = service.get_history(symbol, period="2y").dropna(subset=["Close"])
        earlier = df[[i.date() < session for i in df.index]]
        if len(earlier):
            previous = earlier.index[-1].date()
        average = calc.to_float(earlier["Volume"].tail(20).mean()) if len(earlier) >= 20 else None
        today = df[[i.date() == session for i in df.index]]
        if average and len(today):
            volume_ratio = round(float(today["Volume"].iloc[-1]) / average, 1)
    except Exception:  # noqa: BLE001 - the volume line is then left out
        gaps.append("volume")

    try:
        profile = service.company_profile(symbol)
    except Exception:  # noqa: BLE001
        profile = None
    name = (profile or {}).get("name") or companies.name_of(symbol)

    start, close = disclosures.session_window(session, previous)
    filings, filings_ok = disclosures.recent_filings()
    events, events_ok = disclosures.company_events()
    news, news_ok = _news()
    gaps += [g for g, ok in (("filings", filings_ok), ("events", events_ok), ("news", news_ok)) if not ok]

    own = [f for f in filings if f["symbol"] == symbol and f["importance"] != "routine"]
    reasons = [_event_item(e) for e in events if e["symbol"] == symbol and e["date"] == session]
    reasons += [_filing_item(f) for f in own if start <= f["at"] <= close]
    reasons += _deal_items([(day, d) for day, d in _deals() if d["symbol"] == symbol and day == session])
    articles = [(at, a) for at, a in news if names_company(a["title"], symbol, name)]
    reasons += [_news_item(a) for at, a in articles if start <= at <= close]
    after = [_filing_item(f) for f in own if f["at"] > close] + [_news_item(a) for at, a in articles if at > close]

    market = sector = None
    try:
        board = service.get_index_board()
        nifty = next((i for i in board["headline"] if i["key"] == "NIFTY 50"), None)
        if nifty:
            market = {"name": "Nifty 50", "change_pct": nifty["change_pct"],
                      "shared": _shared(quote.change_pct, nifty["change_pct"])}
        wanted = sector_index(profile)
        row = next((i for i in board["sectors"] if i["name"] == wanted), None)
        if row:
            sector = {"name": row["name"], "change_pct": row["change_pct"],
                      "shared": _shared(quote.change_pct, row["change_pct"])}
    except Exception:  # noqa: BLE001
        gaps.append("indices")

    if quote.change_pct is None:
        verdict = "no_change_data"
    elif abs(quote.change_pct) < SMALL_MOVE_PCT:
        verdict = "small_move"
    elif reasons:
        verdict = "found"
    elif sector and sector["shared"]:
        verdict = "sector"
    elif market and market["shared"]:
        verdict = "market"
    else:
        verdict = "incomplete" if gaps else "no_clear_reason"
    upcoming = [_event_item(e) for e in events if e["symbol"] == symbol and e["date"] > max(session, now.date())]
    return {
        "symbol": symbol, "name": name, "change_pct": quote.change_pct, "session_date": quote.session_date,
        "freshness": quote.freshness.value, "source": quote.source, "verdict": verdict,
        "reasons": reasons[:8], "after_close": after[:5], "upcoming": upcoming[:4],
        "volume_ratio": volume_ratio, "market": market, "sector": sector, "gaps": gaps,
    }
