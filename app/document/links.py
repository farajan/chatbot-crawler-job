"""
Collect links to documents found on crawled pages.

The page crawl never visits documents (they are blocked by the asset filter); instead their links are picked
from each crawled page and downloaded in a separate pass.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from urllib.parse import urldefrag, urlparse

from app.document.formats import DocumentFormat, format_from_url
from app.service.url_utils import normalize_url, should_skip_url

logger = logging.getLogger(__name__)

# Text files for robots, crawlers and security tools, not content for the chatbot
_TECHNICAL_FILE_NAMES = frozenset(
    {"robots.txt", "humans.txt", "ads.txt", "app-ads.txt", "security.txt", "llms.txt", "llms-full.txt"}
)
_TECHNICAL_DIRECTORY = "/.well-known/"


@dataclass
class DocumentLink:
    # Original URL without fragment; the normalized form is lowercased and stripped of params,
    # so it may not be downloadable
    url: str
    format: DocumentFormat
    # Where the link was found and what it said; client exceptions decide by them (app/clients/)
    source_pages: set[str] = field(default_factory=set)
    link_texts: set[str] = field(default_factory=set)


class DocumentLinkCollector:
    """Deduplicates links by normalized URL; the first original URL wins, the pages and texts of all are kept."""

    def __init__(self) -> None:
        self._links: dict[str, DocumentLink] = {}

    @property
    def links(self) -> list[DocumentLink]:
        return list(self._links.values())

    def add_links_from(self, crawl_result) -> None:
        """Never raises: a broken link list must not stop the page crawl."""
        source_page = getattr(crawl_result, "url", None)
        try:
            for url, text in _internal_links(crawl_result):
                self.add(url, source_page=source_page, text=text)
        except Exception:
            logger.exception("Failed to collect document links from %s", source_page)

    def add(self, url: str, source_page: str | None = None, text: str | None = None) -> None:
        url = urldefrag(url.strip()).url
        document_format = format_from_url(url)
        if document_format is None or not _is_http(url) or should_skip_url(url) or is_technical_file(url):
            return
        link = self._links.setdefault(normalize_url(url), DocumentLink(url=url, format=document_format))
        if source_page:
            link.source_pages.add(source_page)
        text = " ".join((text or "").split())
        if text:
            link.link_texts.add(text)


def is_technical_file(url: str) -> bool:
    path = urlparse(url).path.lower()
    return _TECHNICAL_DIRECTORY in path or PurePosixPath(path).name in _TECHNICAL_FILE_NAMES


def _internal_links(crawl_result) -> list[tuple[str, str]]:
    """(URL, link text) of every internal link of a crawled page."""
    links = getattr(crawl_result, "links", None) or {}
    internal_links = links.get("internal", [])
    return [
        (link["href"], str(link.get("text") or ""))
        for link in internal_links
        if isinstance(link, dict) and link.get("href")
    ]


def _is_http(url: str) -> bool:
    return urlparse(url).scheme.lower() in ("http", "https")
