"""Semantic index over recent headlines, rebuilt when the headlines get old."""

from functools import lru_cache

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings

from marketdata import news, service

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
INDEX_TTL = 1800.0


@lru_cache(maxsize=1)
def _embeddings():
    return HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)


def _build():
    # What is indexed here reaches the AI model, so sources that restrict AI use are left out.
    articles = [a for a in news.latest()[0] if a["ai_ok"]]
    if not articles:
        raise LookupError("no headlines to index")
    return FAISS.from_documents(
        [Document(page_content=f"{a['title']}\n{a['desc']}",
                  metadata={k: a[k] for k in ("title", "link", "date", "source")}) for a in articles],
        _embeddings())


def get_vector_store():
    """The index, at most about 30 minutes old while it is in use."""
    return service.cache.get_or_load("news_index", _build, INDEX_TTL, refresh_window=3600.0).value
