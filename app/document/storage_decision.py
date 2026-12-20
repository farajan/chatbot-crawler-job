"""
Decide what to do with a downloaded document: create a crawl page, update one, or only mark one as seen.

Documents keep their original URL, so they are matched by normalized URL (a link may differ between runs
in www., scheme, letter case or tracking params) and by content hash (the same document under another URL).
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from app.db.crawl_page_repository import CrawlPageKey
from app.service.url_utils import normalize_url


class KnownDocuments:
    """Crawl pages of one crawl job, findable by normalized URL and by content hash."""

    def __init__(self, pages: Iterable[CrawlPageKey]) -> None:
        self._by_url: dict[str, CrawlPageKey] = {}
        self._by_hash: dict[str, CrawlPageKey] = {}
        for page in pages:
            self.add(page)

    def find_by_url(self, url: str) -> CrawlPageKey | None:
        return self._by_url.get(normalize_url(url))

    def find_by_hash(self, content_hash: str) -> CrawlPageKey | None:
        return self._by_hash.get(content_hash)

    def add(self, page: CrawlPageKey) -> None:
        self._by_url[normalize_url(page.url)] = page
        # Of several copies of one document, the first one added stays the one found by hash
        self._by_hash.setdefault(page.hash_content, page)


class StorageAction(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    MARK_SEEN = "mark_seen"


@dataclass(frozen=True)
class StorageDecision:
    action: StorageAction
    crawl_page_id: UUID | None = None  # the page to update or mark as seen

    @classmethod
    def create(cls) -> StorageDecision:
        return cls(StorageAction.CREATE)

    @classmethod
    def update(cls, crawl_page_id: UUID) -> StorageDecision:
        return cls(StorageAction.UPDATE, crawl_page_id)

    @classmethod
    def mark_seen(cls, crawl_page_id: UUID) -> StorageDecision:
        return cls(StorageAction.MARK_SEEN, crawl_page_id)


def decide_storage(known: KnownDocuments, url: str, content_hash: str) -> StorageDecision:
    same_content = known.find_by_hash(content_hash)
    if same_content is not None:
        # The same document, under this URL or another one: marking it as seen keeps it from going stale.
        # Other copies are not marked and go stale, also a copy whose text has just become the same.
        return StorageDecision.mark_seen(same_content.id)

    same_url = known.find_by_url(url)
    if same_url is not None:
        return StorageDecision.update(same_url.id)
    return StorageDecision.create()
