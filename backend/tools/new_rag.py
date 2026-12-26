import logging

from langchain_core.tools import tool

from marketdata import news
from rag.vector_store import get_vector_store

logger = logging.getLogger(__name__)


@tool
def news_rag(query: str) -> str:
    """Searches the latest Indian business headlines (Mint, BusinessLine, SEBI, RBI) relevant to the query."""
    try:
        results = get_vector_store().similarity_search(query, k=6)
        silent = [s.name for s in news.SOURCES if s.ai_ok and s.name in news.latest()[1]]
    except Exception as e:  # noqa: BLE001
        logger.info("news search failed: %s", type(e).__name__)
        return "News search is unavailable right now. Do not say that there is no news."

    lines = ["Recent headlines closest to the query:", ""]
    for i, doc in enumerate(results, 1):
        m = doc.metadata
        lines += [f"{i}. {m['title']}", f"   {doc.page_content.partition(chr(10))[2][:300]}",
                  f"   Source: {m['source']} | {m['date'][:16] or 'no date given'}", f"   Link: {m['link']}", ""]
    words = query.lower().split()
    if not any(w in doc.metadata["title"].lower() for doc in results for w in words):
        lines.append("Note: no headline names this directly. These are related market headlines.")
    if silent:
        lines.append(f"Note: {', '.join(silent)} did not answer, so some news may be missing.")
    return "\n".join(lines)
