"""
What is stored as a crawl page for a document.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from app.document.extraction.model import ExtractedDocument

# The API embeds the summary and truncates it to 8000 tokens first
SUMMARY_MAX_CHARACTERS = 20_000


@dataclass(frozen=True)
class PageContent:
    markdown: str
    summary: str
    hash: str


def to_page_content(document: ExtractedDocument) -> PageContent:
    return PageContent(
        markdown=document.markdown,
        summary=build_summary(document.title, document.markdown),
        hash=sha256_hex(document.markdown),
    )


def build_summary(title: str | None, text: str) -> str:
    """Never empty: a page without a summary would be missing from the summary search of the chatbot."""
    excerpt = text[:SUMMARY_MAX_CHARACTERS]
    return f"{title}\n\n{excerpt}" if title else excerpt


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
