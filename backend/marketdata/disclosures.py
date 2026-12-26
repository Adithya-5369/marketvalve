"""Market-wide company filings and upcoming events from the NSE website.

One request returns a day of filings for every company, so the number of
upstream calls does not grow with users or holdings. The one-line summaries are
the ones NSE publishes with each filing; no AI model is involved.

Every reader returns (rows, complete). complete=False means a request failed or
old data was served, so "nothing found" must not be shown as "nothing happened".
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta

from . import calc, companies, service
from .providers import nse

logger = logging.getLogger(__name__)

FILING_DAYS = 5          # covers a long weekend
EVENT_DAYS = 60
FILINGS_TTL = 600.0      # today's list keeps growing
FINAL_TTL = 12 * 3600.0  # a past day does not change
EVENTS_TTL = 3600.0
EQUITY_SERIES = {"EQ", "BE", "BZ", "SM", "ST"}

_ROUTINE = re.compile(
    r"trading window|newspaper|esop|stock option|loss of (?:share )?certificate|duplicate (?:share )?certificate|"
    r"investor complaints|regulation 74|esg rating|depositories and participants", re.IGNORECASE)
_IMPORTANT = re.compile(
    r"outcome of board meeting|financial result|acquisition|orders?/contracts?|merger|amalgamation|demerger|"
    r"scheme of arrangement|credit rating|resignation|cessation|change in management|change in auditors|buy ?back|bonus|"
    r"dividend|record date|stock split|sub-?division|rights issue|action\(s\)|litigation|insolvency|rumour|"
    r"price movement|spurt in volume|sale or disposal|takeover|fraud|default|commercial production|press release|"
    r"agreements|clarification|delisting|preferential|fund ?raising", re.IGNORECASE)

_ABBREVIATION = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Shri|Smt|Rs|Re|No|Nos|Ltd|Co|Inc|St|vs|[A-Z])\.)$")
_SENTENCE_GAP = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")

_EVENT_KINDS = (
    ("results", re.compile(r"financial result", re.IGNORECASE)),
    ("buyback", re.compile(r"buy ?back", re.IGNORECASE)),
    ("bonus", re.compile(r"\bbonus\b", re.IGNORECASE)),
    ("split", re.compile(r"split|sub-?division", re.IGNORECASE)),
    ("rights", re.compile(r"\brights\b", re.IGNORECASE)),
    ("dividend", re.compile(r"dividend", re.IGNORECASE)),
    ("fund_raising", re.compile(r"fund ?raising", re.IGNORECASE)),
)


def filing_importance(category: str, text: str = "") -> str:
    """"important", "normal" or "routine", from the filing's category and first line."""
    if _ROUTINE.search(category) or _ROUTINE.search(text):
        return "routine"
    return "important" if _IMPORTANT.search(category) else "normal"


def short_summary(text: str | None, limit: int = 220) -> str:
    """The first whole sentences that fit in `limit` characters."""
    text = re.sub(r"\s+", " ", (text or "").replace("�", "'")).strip()
    sentences: list[str] = []
    for part in _SENTENCE_GAP.split(text):
        if sentences and _ABBREVIATION.search(sentences[-1]):
            sentences[-1] += f" {part}"
        else:
            sentences.append(part)
    out = ""
    for sentence in sentences:
        longer = f"{out} {sentence}".strip()
        if len(longer) > limit:
            break
        out = longer
    return out or (text[: limit - 1].rstrip() + "…" if len(text) > limit else text)


def _rows(payload) -> list[dict]:
    rows = payload if isinstance(payload, list) else (payload or {}).get("data", [])
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _nse_day(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def _load_filings(day: date) -> list[dict]:
    payload = nse.client.get_json("/api/corporate-announcements",
                                  {"index": "equities", "from_date": _nse_day(day), "to_date": _nse_day(day)})
    out, seen = [], set()
    for item in _rows(payload):
        symbol, category = str(item.get("symbol") or "").upper(), str(item.get("desc") or "").strip()
        at = calc.parse_nse_timestamp(item.get("an_dt"))
        if not symbol or not category or at is None:
            continue
        companies.remember(symbol, item.get("sm_name"))
        first_line = str(item.get("attchmntText") or "")
        detail = short_summary(item.get("voiceSummary") or first_line)
        if (symbol, category, detail) in seen:  # some companies file the same text twice
            continue
        seen.add((symbol, category, detail))
        out.append({
            "id": f"filing:{item.get('seq_id') or f'{symbol}:{at.isoformat()}'}",
            "symbol": symbol, "title": category, "detail": detail, "at": at,
            "link": item.get("attchmntFile"),
            "importance": filing_importance(category, f"{first_line} {detail}"),
        })
    return out


def recent_filings() -> tuple[list[dict], bool]:
    """Filings of all companies over the last few days, newest first."""
    today = calc.now_ist().date()
    rows: list[dict] = []
    complete = True
    for back in range(FILING_DAYS):
        day = today - timedelta(days=back)
        # A list taken during the day must not be reused as that day's final list.
        key = f"filings:{day.isoformat()}:{'final' if back else 'today'}"
        try:
            res = service.cache.get_or_load(key, lambda d=day: _load_filings(d), FINAL_TTL if back else FILINGS_TTL,
                                            0.0 if back else FILINGS_TTL)
        except Exception as e:  # noqa: BLE001 - the other days may still load
            logger.info("filings of %s unavailable: %s", day, e)
            complete = False
            continue
        rows += res.value
        complete = complete and not res.stale
    return sorted(rows, key=lambda r: r["at"], reverse=True), complete


def _event_kind(text: str) -> str:
    return next((kind for kind, pattern in _EVENT_KINDS if pattern.search(text)), "meeting")


def _parse_day(text) -> date | None:
    at = calc.parse_nse_timestamp(text)
    return at.date() if at else None


def _range() -> dict:
    today = calc.now_ist().date()
    return {"index": "equities", "from_date": _nse_day(today - timedelta(days=FILING_DAYS)),
            "to_date": _nse_day(today + timedelta(days=EVENT_DAYS))}


def _load_board_meetings() -> list[dict]:
    out = []
    for item in _rows(nse.client.get_json("/api/event-calendar", _range())):
        symbol, day, purpose = str(item.get("symbol") or "").upper(), _parse_day(item.get("date")), str(item.get("purpose") or "")
        if symbol and day:
            companies.remember(symbol, item.get("company"))
            out.append({"id": f"meeting:{symbol}:{day}:{purpose[:40]}", "symbol": symbol, "company": item.get("company") or symbol,
                        "date": day, "type": "board_meeting", "kind": _event_kind(purpose),
                        "title": f"Board meeting: {purpose}" if purpose else "Board meeting",
                        "detail": short_summary(item.get("bm_desc"))})
    return out


def _load_corporate_actions() -> list[dict]:
    out = []
    for item in _rows(nse.client.get_json("/api/corporates-corporateActions", _range())):
        symbol, day, subject = str(item.get("symbol") or "").upper(), _parse_day(item.get("exDate")), str(item.get("subject") or "").strip()
        if symbol and day and item.get("series") in EQUITY_SERIES:
            companies.remember(symbol, item.get("comp"))
            out.append({"id": f"action:{symbol}:{day}:{subject[:40]}", "symbol": symbol, "company": item.get("comp") or symbol,
                        "date": day, "type": "ex_date", "kind": _event_kind(subject), "title": subject or "Corporate action",
                        "detail": "Ex-date: shares bought from this day do not get it."
                        if _event_kind(subject) in ("dividend", "bonus", "rights") else "Ex-date"})
    return out


def company_events() -> tuple[list[dict], bool]:
    """Board meetings and ex-dates of all companies, from a few days back to 60 days ahead."""
    rows: list[dict] = []
    complete = True
    for key, load in (("events:meetings", _load_board_meetings), ("events:actions", _load_corporate_actions)):
        try:
            res = service.cache.get_or_load(key, load, EVENTS_TTL, EVENTS_TTL)
        except Exception as e:  # noqa: BLE001
            logger.info("%s unavailable: %s", key, e)
            complete = False
            continue
        rows += res.value
        complete = complete and not res.stale
    return sorted(rows, key=lambda r: (r["date"], r["symbol"])), complete


def session_window(session: date, previous: date | None = None) -> tuple[datetime, datetime]:
    """From the close before a session to its own close, in IST."""
    if previous is None:
        previous = session - timedelta(days=1)
        while previous.weekday() >= 5:
            previous -= timedelta(days=1)
    return (datetime.combine(previous, calc.MARKET_CLOSE, calc.IST), datetime.combine(session, calc.MARKET_CLOSE, calc.IST))
