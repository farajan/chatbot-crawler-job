"""
Collect links to documents (PDF) found on crawled pages.

The BFS crawl never visits documents (they are blocked by the asset filter); instead we pick
their links from each crawled page and download them in a separate pass.
"""
from __future__ import annotations

from urllib.parse import parse_qsl, urldefrag, urlparse

from app.service.url_utils import normalize_url, should_skip_url

DOCUMENT_EXTENSIONS: tuple[str, ...] = (".pdf",)


def is_document_url(url: str) -> bool:
    """True if the URL path, or a query value (download.php?file=cenik.pdf), ends with a document extension."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    if parsed.path.lower().endswith(DOCUMENT_EXTENSIONS):
        return True
    return any(
        value.lower().split("?")[0].endswith(DOCUMENT_EXTENSIONS)
        for _, value in parse_qsl(parsed.query)
    )


class DocumentLinkCollector:
    """
    Deduplicates document links by normalized URL but keeps the original URL as the value:
    the normalized form is lowercased and stripped of params, so it may not be downloadable.
    """

    def __init__(self) -> None:
        self._links: dict[str, str] = {}

    @property
    def links(self) -> dict[str, str]:
        return self._links

    def add_from_result(self, result) -> None:
        links = getattr(result, "links", None) or {}
        for link in links.get("internal", []):
            href = link.get("href") if isinstance(link, dict) else None
            if href:
                self.add(href)

    def add(self, url: str) -> None:
        url = urldefrag(url.strip()).url
        if not is_document_url(url) or should_skip_url(url):
            return
        self._links.setdefault(normalize_url(url), url)
