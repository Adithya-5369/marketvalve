"""Headlines from several publishers and regulators, through the RSS feeds they offer.

Only the title, a short summary and the link are kept. Each source is listed
with its terms in docs/DATA_SOURCES.md. Sources whose terms restrict AI use
have ai_ok=False: people see their headlines, but no AI model ever does.
"""

from __future__ import annotations

import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Callable

import requests
from bs4 import BeautifulSoup

from . import calc, service

logger = logging.getLogger(__name__)

TTL = 900.0
ITEMS_PER_FEED = 25
TIMEOUT = 10
_HEADERS = {"User-Agent": "MarketValve/2.0 (RSS reader)"}


@dataclass(frozen=True)
class Source:
    name: str
    feeds: tuple[str, ...]
    ai_ok: bool
    keep: Callable[[str, str], bool] | None = None  # (title, link) -> worth showing
    max_age_days: int = 3


# SEBI's feed is mostly orders and recovery notices against individuals.
def _sebi_notice(title: str, link: str) -> bool:
    return "/press-releases/" in link or "/circulars/" in link


_RBI_ROUTINE = re.compile(
    r"auction|money market operations|treasury bill|government (?:stock|securities)|weekly statistical|reserve money"
    r"|money supply|hindi|lending and deposit rates|sectoral deployment", re.IGNORECASE)


def _rbi_notice(title: str, link: str) -> bool:
    return not _RBI_ROUTINE.search(title)


SOURCES = (
    Source("ET Markets", (
        "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
        "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
        "https://economictimes.indiatimes.com/opinion/et-commentary/rssfeeds/897228639.cms",
    ), ai_ok=False),
    Source("Mint", (
        "https://www.livemint.com/rss/markets",
        "https://www.livemint.com/rss/companies",
    ), ai_ok=True),
    Source("BusinessLine", (
        "https://www.thehindubusinessline.com/markets/stock-markets/feeder/default.rss",
        "https://www.thehindubusinessline.com/markets/feeder/default.rss",
        "https://www.thehindubusinessline.com/companies/feeder/default.rss",
    ), ai_ok=True),
    Source("SEBI", ("https://www.sebi.gov.in/sebirss.xml",), ai_ok=True, keep=_sebi_notice, max_age_days=7),
    Source("RBI", ("https://www.rbi.org.in/pressreleases_rss.xml",), ai_ok=True, keep=_rbi_notice, max_age_days=7),
)

_last_good: dict[str, list[dict]] = {}  # feed -> its articles, for when one feed fails


def _published(text: str) -> str:
    """Feed time as ISO text in IST, a plain date when the feed gives no time, or "" when unreadable.

    Feeds without a time zone are Indian, so IST is assumed.
    """
    text = text.strip()
    try:
        at = parsedate_to_datetime(text)
    except (ValueError, TypeError, IndexError):
        day = re.match(r"(\d{1,2} [A-Za-z]{3}),? (\d{4})\b", text)  # SEBI: "24 Dec, 2026 +0530"
        try:
            return datetime.strptime(" ".join(day.groups()), "%d %b %Y").date().isoformat() if day else ""
        except ValueError:
            return ""
    return (at.astimezone(calc.IST) if at.tzinfo else at.replace(tzinfo=calc.IST)).isoformat()


def _clean(node) -> str:
    """Feed text without markup or undecodable characters."""
    if node is None:
        return ""
    text = BeautifulSoup(html.unescape(node.text), "html.parser").get_text(" ")
    return re.sub(r"\s+", " ", text.replace("�", "'")).strip()


def _read_feed(source: Source, url: str) -> list[dict]:
    res = requests.get(url, timeout=TIMEOUT, headers=_HEADERS)
    res.raise_for_status()
    items = BeautifulSoup(res.content, "xml").find_all("item")
    if not items:
        raise LookupError("no items in the feed")
    out = []
    for item in items:
        title = _clean(item.find("title"))
        link = item.find("link").text.strip() if item.find("link") else ""
        if not title or (source.keep and not source.keep(title, link)):
            continue
        desc = _clean(item.find("description"))[:300]
        out.append({
            "title": title,
            "desc": "" if desc == title else desc,
            "link": link,
            "date": _published(item.find("pubDate").text) if item.find("pubDate") else "",
            "source": source.name,
            "ai_ok": source.ai_ok,
        })
        if len(out) == ITEMS_PER_FEED:
            break
    return out


def _load() -> dict:
    feeds = [(source, url) for source in SOURCES for url in source.feeds]

    def read(feed: tuple[Source, str]) -> tuple[list[dict], bool]:
        source, url = feed
        try:
            _last_good[url] = _read_feed(source, url)
            return _last_good[url], True
        except Exception as e:  # noqa: BLE001 - the other feeds may still work
            logger.info("news feed of %s failed: %s", source.name, type(e).__name__)
            return _last_good.get(url, []), False

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(read, feeds))

    now = calc.now_ist()
    cutoff = {s.name: (now - timedelta(days=s.max_age_days)).isoformat() for s in SOURCES}
    titles: set[str] = set()
    links: set[str] = set()  # live blogs come back under a new title with the same link
    articles = []
    for a in (a for rows, _ in results for a in rows):
        title = a["title"].lower()
        if title in titles or a["link"] in links or (a["date"] and a["date"] < cutoff[a["source"]]):
            continue
        titles.add(title)
        if a["link"]:
            links.add(a["link"])
        articles.append(a)
    if not articles:
        raise LookupError("no news available")
    failed = {source.name for (source, _), (_, ok) in zip(feeds, results) if not ok}
    return {"articles": sorted(articles, key=lambda a: a["date"], reverse=True),
            "missing": [s.name for s in SOURCES if s.name in failed]}


def latest() -> tuple[list[dict], list[str]]:
    """(recent headlines, newest first; names of the sources that did not fully answer).

    Refreshed every 15 minutes for all users together.
    """
    everyone = [s.name for s in SOURCES]
    try:
        res = service.cache.get_or_load("news", _load, TTL, refresh_window=3600.0)
    except Exception as e:  # noqa: BLE001
        logger.info("news unavailable: %s", type(e).__name__)
        return [], everyone
    return res.value["articles"], everyone if res.stale else res.value["missing"]
