"""
Město Černošice, https://www.mestocernosice.cz

The site links about 9 750 documents, mostly archives nobody asks the chatbot about. Without exceptions the
document limit was spent in crawl order (newsletters from 2002 on) and current regulations, prices and the budget
were never downloaded. See documents.py for what is kept.
"""
from uuid import UUID

from app.clients.mestocernosice.documents import keep_document

USER_IDS = {
    UUID("019d595a-60fa-738f-9cc4-a88be31ab16f"),  # staging
    UUID("019d359b-a5b6-75a1-9af9-3905e7ec23a2"),  # production
}

MAX_DOCUMENTS = 2000  # about 600 documents are kept; the rest is room for new ones

# A small site that stopped answering during the crawl of 2026-12-22: at most 5 pages at once instead of 20
PARALLEL_PAGES = 5

__all__ = ["USER_IDS", "MAX_DOCUMENTS", "PARALLEL_PAGES", "keep_document"]
