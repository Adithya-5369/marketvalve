import html
import json
import logging
import os
import re
import threading
import traceback
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool

from agents import llm_router
from marketdata import calc, companies, service
from marketdata.providers import nse
from marketdata.resilience import TTLCache

load_dotenv()
logger = logging.getLogger(__name__)

# Headline sentiment is kept on disk so a restart does not spend LLM quota again.
SENTIMENT_CACHE_FILE = os.path.join(os.path.dirname(__file__), "sentiment_cache.json")
DISCLOSURE_TTL = 300.0
NEWS_TTL = 900.0
NEWS_MAX_AGE_DAYS = 3
SENTIMENT_BATCH = 15

NEWS_FEEDS = [
    # --- ET Markets only ---
    "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
    "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "https://economictimes.indiatimes.com/opinion/et-commentary/rssfeeds/897228639.cms",
]



def _sentiment_invoke(messages):
    # Public headlines only (no user data), so any free provider may answer.
    # Background work never falls through to a paid provider.
    return llm_router.invoke(messages, tools=None, private_context=False, free_only=True)

SENTIMENT_PROMPT = """You are a financial sentiment analyst for the Indian stock market.
Analyze each news headline and return a JSON array with one object per headline.
IMPORTANT: Do NOT use <think> tags. Return ONLY a valid JSON array immediately.
No reasoning, no explanation — just the JSON array.

For EACH headline return:
- "index": the headline number (0-based)
- "sentiment": exactly one of "Bullish", "Bearish", or "Neutral"
- "confidence": a number from 1-10 (10 = very confident)
- "signal_type": one of: "FII Activity", "Insider Trade", "Bulk/Block Deal", "Analyst Rating", "Breakout", "Breakdown", "Earnings", "Policy/Macro", "Sector Move", "Management Commentary", "Regulatory Change", "General"
- "reason": one short sentence explaining why (max 15 words)

Rules:
- Only financial/market news should get Bullish or Bearish. Non-market news = Neutral.
- FII buying, upgrades, breakouts, strong earnings = Bullish
- FII selling, downgrades, breakdowns, weak earnings = Bearish
- Management guidance raise, positive outlook, expansion plans = Bullish
- Management guidance cut, cautious outlook, hiring freeze = Bearish
- Regulatory approvals, license grants = Bullish
- Regulatory actions, penalties, bans = Bearish
- Mixed or unclear = Neutral with lower confidence

Return ONLY a valid JSON array. No markdown, no explanation."""


def _load_sentiment_cache():
    try:
        if os.path.exists(SENTIMENT_CACHE_FILE):
            with open(SENTIMENT_CACHE_FILE) as f:
                c = json.load(f)
            if c.get("date") == datetime.now().strftime("%Y-%m-%d"):
                return c.get("results", {})
    except Exception:
        pass
    return {}


def _save_sentiment_cache(results: dict):
    try:
        with open(SENTIMENT_CACHE_FILE, "w") as f:
            json.dump({
                "date": datetime.now().strftime("%Y-%m-%d"),
                "results": results,
            }, f)
    except Exception:
        pass


def _analyze_sentiment_batch(headlines: list[str]) -> list[dict]:
    if not headlines:
        return []

    numbered = "\n".join(f"{i}. {h}" for i, h in enumerate(headlines))

    try:
        response = _sentiment_invoke([
            SystemMessage(content=SENTIMENT_PROMPT),
            HumanMessage(content=f"Analyze these {len(headlines)} headlines:\n\n{numbered}"),
        ])

        text = response.content.strip()

        # Guard: empty response
        if not text:
            logger.info("sentiment: empty response")
            return []

        if "<think>" in text and "</think>" not in text:
            # Model cut off — try to extract any JSON after the think tag
            after_think = text.split("<think>")[-1]
            json_match = re.search(r'\[[\s\S]*\]', after_think)
            if json_match:
                text = json_match.group(0)
            else:
                return []

        # Strip markdown fences if present
        if "```" in text:
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
            text = text.strip()

        # Guard: not JSON
        if not text.startswith("["):
            logger.info("sentiment: response was not a JSON array")
            return []

        parsed = json.loads(text)
        return parsed if isinstance(parsed, list) else []

    except json.JSONDecodeError as e:
        logger.info("sentiment failed: %s", type(e).__name__)
        return []
    except Exception as e:
        logger.info("sentiment failed: %s", type(e).__name__)
        return []



def _nse_json(path: str, params: dict | None = None):
    """NSE disclosure JSON through the shared, throttled client and cache."""
    key = f"nse:{path}:" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()))
    return service.cache.get_or_load(key, lambda: nse.client.get_json(path, params), DISCLOSURE_TTL,
                                     refresh_window=1800.0).value


def _is_all(query: str) -> bool:
    return query in ("", "ALL", "MARKET", "TODAY")


def _rows(data) -> list:
    rows = data if isinstance(data, list) else data.get("data", [])
    return rows if isinstance(rows, list) else []


def fetch_nse_deals(deal_type: str = "bulk") -> list:
    """Bulk or block deals from the latest NSE snapshot."""
    try:
        data = _nse_json("/api/snapshot-capital-market-largedeal")
        return data.get("BULK_DEALS_DATA" if deal_type == "bulk" else "BLOCK_DEALS_DATA") or []
    except Exception as e:  # noqa: BLE001
        logger.info("%s deals unavailable: %s", deal_type, e)
        return []


def fetch_deals(query: str = "") -> list[dict]:
    """Bulk and block deals as rows, largest value first."""
    out = []
    for kind in ("block", "bulk"):
        for d in fetch_nse_deals(kind):
            symbol = str(d.get("symbol", "")).upper()
            if not _is_all(query) and query != symbol:
                continue
            qty, price = calc.to_float(d.get("qty")), calc.to_float(d.get("watp"))
            out.append({
                "symbol": symbol, "name": d.get("name"), "type": kind.title(), "client": d.get("clientName"),
                "side": "BUY" if str(d.get("buySell", "")).upper().startswith("B") else "SELL",
                "qty": qty, "price": price, "value": round(qty * price) if qty and price else None,
                "date": d.get("date"),
            })
    return sorted(out, key=lambda r: r["value"] or 0, reverse=True)


def fetch_nse_direct_deals(query_upper: str = "") -> str:
    """Fetch bulk+block deals from NSE API and format output."""
    bulk = fetch_nse_deals("bulk")
    block = fetch_nse_deals("block")
    all_deals = [(d, "Bulk") for d in bulk] + [(d, "Block") for d in block]

    if not all_deals:
        return ""

    is_specific = query_upper not in ["ALL", "MARKET", "TODAY", ""]

    if is_specific:
        filtered = [
            (d, t) for d, t in all_deals
            if query_upper in str(d.get("symbol", "")).upper()
            or query_upper in str(d.get("name", "")).upper()
            or query_upper in str(d.get("clientName", "")).upper()
        ]
    else:
        filtered = all_deals[:15]

    if not filtered and is_specific:
        return (
            f"No bulk or block deals found for {query_upper} today.\n"
            f"Total market deals today: {len(all_deals)}\n"
            f"Source: NSE India (nseindia.com)"
        )

    output = f"[NSE Deal Data — {datetime.now().strftime('%d %b %Y')}]\n"
    output += f"Total deals today: {len(all_deals)}\n\n"
    if is_specific:
        output += f"Deals for {query_upper}:\n\n"

    buy_lines = []
    sell_lines = []

    for d, dtype in filtered[:10]:
        symbol   = d.get("symbol", "N/A")
        client   = d.get("clientName", "Unknown")
        qty      = d.get("qty", d.get("quantity", "N/A"))
        price    = d.get("watp", d.get("price", "N/A"))
        buy_sell = d.get("buySell", d.get("buy_sell", "N/A"))
        date     = d.get("date", datetime.now().strftime("%d-%b-%Y"))

        line = (
            f"• {dtype} Deal | {symbol}\n"
            f"  Client: {client}\n"
            f"  Action: {buy_sell} | Qty: {qty} | Price: ₹{price} | Date: {date}\n"
        )
        if str(buy_sell).upper() in ["B", "BUY"]:
            buy_lines.append(line)
        else:
            sell_lines.append(line)

    if buy_lines:
        output += "🟢 BUY SIGNALS:\n" + "\n".join(buy_lines) + "\n"
    if sell_lines:
        output += "🔴 SELL SIGNALS:\n" + "\n".join(sell_lines)

    output += "\nSource: NSE India (nseindia.com)"
    return output



def _parse_pub_date(text: str) -> datetime | None:
    try:
        parsed = parsedate_to_datetime(text.strip())
    except (ValueError, TypeError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=calc.IST)


def _clean_text(node) -> str:
    """Feed text without markup or undecodable characters."""
    if node is None:
        return ""
    text = BeautifulSoup(html.unescape(node.text), "html.parser").get_text(" ")
    return re.sub(r"\s+", " ", text.replace("\ufffd", "'")).strip()


def _load_market_news() -> list[dict]:
    articles: dict[str, dict] = {}
    links: set[str] = set()  # live blogs come back under a new title with the same link
    cutoff = calc.now_ist() - timedelta(days=NEWS_MAX_AGE_DAYS)
    for feed in NEWS_FEEDS:
        try:
            res = requests.get(feed, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            items = BeautifulSoup(res.content, "xml").find_all("item")[:20]
        except Exception as e:  # noqa: BLE001 - other feeds may still work
            logger.info("news feed failed: %s", e)
            continue
        for item in items:
            title = _clean_text(item.find("title"))
            published = _parse_pub_date(item.find("pubDate").text) if item.find("pubDate") else None
            link = item.find("link").text.strip() if item.find("link") else ""
            if not title or link in links or (published and published < cutoff):
                continue
            if link:
                links.add(link)
            articles.setdefault(title.lower(), {
                "title": title,
                "desc": _clean_text(item.find("description"))[:300],
                "link": link,
                "date": published.isoformat() if published else "",
                "source": "ET Markets",
            })
    if not articles:
        raise LookupError("no news available")
    return sorted(articles.values(), key=lambda a: a["date"], reverse=True)


def fetch_market_news() -> list[dict]:
    """Recent headlines, newest first. Refreshed every 15 minutes."""
    try:
        return service.cache.get_or_load("news", _load_market_news, NEWS_TTL, refresh_window=3600.0).value
    except Exception as e:  # noqa: BLE001
        logger.info("news unavailable: %s", e)
        return []


_classify_lock = threading.Lock()
_classify_attempts = TTLCache(max_entries=2048)  # headline -> time of the last attempt


def _classification_due(title: str) -> bool:
    entry = _classify_attempts.peek(title[:100])
    return entry is None or entry.age() > 600


def _classify(articles: list[dict]) -> None:
    """Ask the LLM for the sentiment of headlines that have none yet."""
    with _classify_lock:
        known = _load_sentiment_cache()
        todo = [a for a in articles if a["title"][:100] not in known]
        for start in range(0, len(todo), SENTIMENT_BATCH):
            batch = todo[start:start + SENTIMENT_BATCH]
            for result in _analyze_sentiment_batch([a["title"] for a in batch]):
                idx = calc.to_int(result.get("index")) if isinstance(result, dict) else None
                if idx is not None and 0 <= idx < len(batch):
                    known[batch[idx]["title"][:100]] = result
        _save_sentiment_cache(known)


def news_with_sentiment(query: str = "", limit: int = 40) -> tuple[list[dict], bool]:
    """Headlines with any known sentiment, without waiting for the LLM.

    Returns (rows, pending). Unclassified headlines have sentiment None and are
    classified in the background. Each headline is tried at most once every ten
    minutes, whichever search asks for it.
    """
    articles = fetch_market_news()
    if not _is_all(query):
        symbol = query.upper()
        articles = [a for a in articles if companies.names_company(f"{a['title']} {a['desc']}", symbol)]
    articles = articles[:limit]
    known = _load_sentiment_cache()
    missing = [a for a in articles if a["title"][:100] not in known]
    due = [a for a in missing if _classification_due(a["title"])]
    if due:
        for a in due:
            _classify_attempts.set(a["title"][:100], True)
        threading.Thread(target=_classify, args=(due,), daemon=True).start()
    rows = []
    for a in articles:
        r = known.get(a["title"][:100]) or {}
        rows.append({**a, "sentiment": r.get("sentiment"), "type": r.get("signal_type"),
                     "confidence": r.get("confidence"), "reason": r.get("reason")})
    return rows, bool(missing) and _classify_lock.locked()


def detect_signals(articles, query_upper, wait: bool = True):
    """Classified headlines, most confident first. wait=False uses known results only."""
    filtered = [a for a in articles
                if _is_all(query_upper) or query_upper.lower() in f"{a['title']} {a['desc']}".lower()]
    if wait:
        _classify(filtered)
    known = _load_sentiment_cache()
    signals = []
    for art in filtered:
        result = known.get(art["title"][:100])
        if not result:
            continue
        label = result.get("sentiment", "Neutral")
        confidence = result.get("confidence", 5)
        if label == "Neutral" and confidence < 5:
            continue
        signals.append({
            **art,
            "signals": [result.get("signal_type", "General")],
            "sentiment": {"Bullish": "🟢 Bullish", "Bearish": "🔴 Bearish"}.get(label, "⚪ Neutral"),
            "confidence": confidence,
            "reason": result.get("reason", ""),
        })
    signals.sort(key=lambda x: x["confidence"] or 0, reverse=True)
    return signals


def fetch_corporate_filings(query_upper: str = "") -> list:
    """Fetch corporate announcements from NSE (board meetings, AGMs, acquisitions, etc.)."""
    try:
        params = {"index": "equities"}
        if not _is_all(query_upper):
            params["symbol"] = query_upper
        data = _nse_json("/api/corporate-announcements", params)
        filings = []
        items = _rows(data)
        high_impact = [
            "board meeting", "quarterly", "results", "dividend", "bonus",
            "acquisition", "merger", "buyback", "rights issue", "split",
            "credit rating", "preferential", "agm", "egm", "resignation",
            "appointment", "promoter", "pledge", "restructuring"
        ]
        for item in (items[:50] if isinstance(items, list) else []):
            subject = item.get("desc", item.get("subject", ""))
            symbol = item.get("symbol", item.get("sm_name", ""))
            an_date = item.get("an_dt", item.get("date", ""))
            subj_lower = subject.lower()
            is_high_impact = any(kw in subj_lower for kw in high_impact)
            
            if symbol and subject:
                filings.append({
                    "symbol": symbol,
                    "company": item.get("sm_name"),
                    "subject": subject[:200],
                    "detail": (item.get("attchmntText") or "")[:300],
                    "link": item.get("attchmntFile"),
                    "date": an_date,
                    "high_impact": is_high_impact,
                })
        
        filings.sort(key=lambda x: x.get("high_impact", False), reverse=True)
        return filings[:20]
    except Exception as e:
        logger.info("corporate filings unavailable: %s", e)
        return []


def format_filings_text(filings: list) -> str:
    """Format filings for the AI tool output."""
    if not filings:
        return ""
    output = "\n[Corporate Filings & Announcements]\n"
    for f in filings[:8]:
        impact = "⚡" if f.get("high_impact") else "📋"
        output += f"{impact} {f['symbol']} — {f['subject']}\n"
        if f.get("date"):
            output += f"  Date: {f['date']}\n"
    output += f"Total filings found: {len(filings)}\nSource: NSE India\n"
    return output




MGMT_KEYWORDS = [
    "investor presentation", "investor update", "management discussion",
    "management commentary", "con-call", "concall", "conference call",
    "earnings call", "guidance", "outlook", "business update",
    "annual report", "chairman", "md&a", "management analysis",
    "ceo letter", "strategy update", "analyst meet", "investor meet",
    "business review", "corporate presentation", "growth outlook",
    "capex plan", "expansion plan", "order book update", "pipeline update",
]


def fetch_management_commentary(query_upper: str = "") -> list:
    """Fetch management commentary signals from NSE corporate announcements.
    Filters corporate filings for investor presentations, MD&A, guidance updates,
    con-call transcripts, and strategy communications — all free from NSE.
    """
    try:
        params = {"index": "equities"}
        if not _is_all(query_upper):
            params["symbol"] = query_upper
        data = _nse_json("/api/corporate-announcements", params)
        items = _rows(data)

        commentary = []
        for item in (items[:100] if isinstance(items, list) else []):
            subject = item.get("desc", item.get("subject", ""))
            symbol = item.get("symbol", item.get("sm_name", ""))
            an_date = item.get("an_dt", item.get("date", ""))
            subj_lower = subject.lower()

            matched_keywords = [kw for kw in MGMT_KEYWORDS if kw in subj_lower]
            if not matched_keywords:
                continue

            if any(k in subj_lower for k in ["investor presentation", "analyst meet", "investor meet", "corporate presentation"]):
                commentary_type = "Investor Presentation"
            elif any(k in subj_lower for k in ["con-call", "concall", "conference call", "earnings call"]):
                commentary_type = "Earnings Call"
            elif any(k in subj_lower for k in ["guidance", "outlook", "growth outlook"]):
                commentary_type = "Guidance Update"
            elif any(k in subj_lower for k in ["management discussion", "md&a", "management analysis", "management commentary"]):
                commentary_type = "MD&A"
            elif any(k in subj_lower for k in ["capex plan", "expansion plan", "strategy update", "pipeline update"]):
                commentary_type = "Strategy Update"
            else:
                commentary_type = "Management Update"

            commentary.append({
                "symbol": symbol,
                "subject": subject[:200],
                "date": an_date,
                "type": commentary_type,
                "keywords": matched_keywords[:3],
            })

        return commentary[:15]
    except Exception as e:
        logger.info("management commentary unavailable: %s", e)
        return []


def format_commentary_text(commentary: list) -> str:
    """Format management commentary for the AI tool output."""
    if not commentary:
        return ""
    output = "\n[Management Commentary & Guidance]\n"
    for c in commentary[:6]:
        type_icon = {
            "Investor Presentation": "📊",
            "Earnings Call": "📞",
            "Guidance Update": "🎯",
            "MD&A": "📝",
            "Strategy Update": "🚀",
            "Management Update": "💼",
        }.get(c.get("type", ""), "💼")
        output += f"{type_icon} {c['symbol']} [{c['type']}] — {c['subject']}\n"
        if c.get("date"):
            output += f"  Date: {c['date']}\n"
    output += f"Total commentary found: {len(commentary)}\nSource: NSE India Corporate Filings\n"
    return output



def fetch_insider_trades(query_upper: str = "") -> list:
    """Fetch insider/promoter trading data from NSE PIT regulations."""
    try:
        params = {"index": "equities"}
        if not _is_all(query_upper):
            params["symbol"] = query_upper
        data = _nse_json("/api/corporates-pit", params)
        trades = []
        items = _rows(data)
        for item in (items[:30] if isinstance(items, list) else []):
            symbol = item.get("symbol", "")
            person = item.get("acqName", item.get("personName", ""))
            category = item.get("personCategory", item.get("categoryOfPerson", ""))
            buy_sell = item.get("buyOrSell", item.get("typeOfTransaction", ""))
            qty = item.get("secAcq", item.get("noOfSecurities", ""))
            date = item.get("intimDt", item.get("date", ""))
            value = item.get("secVal", item.get("valueOfSecurities", ""))
            
            if symbol and person:
                trades.append({
                    "symbol": symbol,
                    "person": person[:80],
                    "category": category,
                    "action": buy_sell,
                    "qty": str(qty),
                    "value": str(value),
                    "date": date,
                })
        return trades[:20]
    except Exception as e:
        logger.info("insider trades unavailable: %s", e)
        return []


def format_insider_text(trades: list) -> str:
    """Format insider trades for the AI tool output."""
    if not trades:
        return ""
    output = "\n[Insider / Promoter Trading Activity]\n"
    for t in trades[:8]:
        action_emoji = "🟢 BUY" if "buy" in str(t.get("action", "")).lower() else "🔴 SELL"
        output += f"{action_emoji} — {t['symbol']}\n"
        output += f"  Person: {t['person']} ({t.get('category', 'N/A')})\n"
        if t.get("qty"):
            output += f"  Qty: {t['qty']}"
        if t.get("value"):
            output += f" | Value: ₹{t['value']}"
        output += f"\n  Date: {t.get('date', 'N/A')}\n"
    output += f"Total insider trades found: {len(trades)}\nSource: NSE India (SAST/PIT)\n"
    return output



def fetch_quarterly_results(query_upper: str = "") -> list:
    """Results filed in the last 120 days. NSE's list does not include the figures."""
    try:
        params = {"index": "equities", "period": "Quarterly"}
        if not _is_all(query_upper):
            params["symbol"] = query_upper
        cutoff = calc.now_ist().replace(tzinfo=None) - timedelta(days=120)
        recent = []
        for item in _rows(_nse_json("/api/corporates-financial-results", params)):
            try:
                filed = datetime.strptime(item.get("filingDate") or "", "%d-%b-%Y %H:%M")
            except ValueError:
                continue
            if filed >= cutoff:
                recent.append((filed, item))
        recent.sort(key=lambda r: r[0], reverse=True)
        return [{"symbol": i.get("symbol", ""), "period": f"{i.get('relatingTo', '')} to {i.get('toDate', '')}",
                 "date": i.get("filingDate", ""), "link": i.get("xbrl")} for _, i in recent[:15]]
    except Exception as e:  # noqa: BLE001
        logger.info("quarterly results unavailable: %s", e)
        return []


def format_results_text(results: list) -> str:
    """Format quarterly results for the AI tool output."""
    if not results:
        return ""
    output = "\n[Quarterly Financial Results]\n"
    for r in results[:6]:
        output += f"📊 {r['symbol']} — {r.get('period', 'N/A')}\n"
        if r.get("revenue"):
            output += f"  Revenue: ₹{r['revenue']} Cr"
        if r.get("net_profit"):
            output += f" | Net Profit: ₹{r['net_profit']} Cr"
        if r.get("eps"):
            output += f" | EPS: ₹{r['eps']}"
        output += f"\n  Reported: {r.get('date', 'N/A')}\n"
    output += f"Total results found: {len(results)}\nSource: NSE India\n"
    return output

@tool
def opportunity_radar(query: str) -> str:
    """
    Comprehensive investment signal scanner for Indian markets.
    Scans: NSE bulk/block deals, corporate filings, insider/promoter trades,
    quarterly results, and AI sentiment from ET Markets news.
    Detects: FII/DII activity, bulk deals, block deals, insider trades,
    corporate announcements, earnings, analyst upgrades/downgrades, breakouts.
    Use for: institutional activity, bulk/block deals, insider trading, filings,
    quarterly results, market signals, promoter activity.
    Input: stock ticker like HDFCBANK, RELIANCE, TCS — or 'all' for market-wide.
    """
    try:
        query_upper = query.upper().strip().replace(".NS", "")
        is_specific = query_upper not in ["ALL", "MARKET", "TODAY", ""]

        direct_result = fetch_nse_direct_deals(query_upper)

        articles = fetch_market_news()
        signals  = detect_signals(articles, query_upper if is_specific else "")

        filings = fetch_corporate_filings(query_upper)

        insider = fetch_insider_trades(query_upper)

        results = fetch_quarterly_results(query_upper)

        commentary = fetch_management_commentary(query_upper)

        output = f"[Opportunity Radar — {datetime.now().strftime('%d %b %Y')}]\n"
        if is_specific:
            output += f"Stock: {query_upper}\n\n"

        if direct_result:
            output += direct_result + "\n\n"
        else:
            output += "NSE deal data unavailable at this time.\n\n"

        output += format_filings_text(filings)

        output += format_commentary_text(commentary)

        output += format_insider_text(insider)

        output += format_results_text(results)

        if signals:
            bullish = sum(1 for s in signals if "Bullish" in s["sentiment"])
            bearish = sum(1 for s in signals if "Bearish" in s["sentiment"])
            overall = (
                "🟢 BULLISH" if bullish > bearish
                else "🔴 BEARISH" if bearish > bullish
                else "⚪ MIXED"
            )
            output += f"\n[AI Sentiment Analysis — {len(signals)} signals | {len(articles)} articles scanned]\n"
            output += f"Overall: {overall} | Bullish: {bullish} | Bearish: {bearish}\n\n"
            for s in signals[:5]:
                conf = s.get('confidence', '?')
                reason = s.get('reason', '')
                output += f"{s['sentiment']} [{conf}/10] — {', '.join(s['signals'])}\n"
                output += f"  {s['title']}\n"
                if reason:
                    output += f"  Reason: {reason}\n"
                if s['desc']:
                    output += f"  {s['desc'][:150]}...\n"
                source = s.get('source', 'ET Markets')
                output += f"  Source: {source} | {s['date'][:16]}\n\n"
            
        elif not direct_result and not filings and not insider and not results:
            output += f"No signals found for {query_upper} today.\n"
            output += f"Scanned {len(articles)} articles from ET Markets.\n"

        return output

    except Exception as e:
        traceback.print_exc()
        return f"Error in opportunity radar: {str(e)}"