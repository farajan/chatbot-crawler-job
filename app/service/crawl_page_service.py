"""
Service layer for crawl page domain operations.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from uuid_utils import uuid7

import logging

from app.db.crawl_page_repository import CrawlPageKey, CrawlPageRepository, get_crawl_page_repository
from app.domin.crawl_page import CrawlPage
from app.service.url_utils import normalize_url, should_skip_url

logger = logging.getLogger(__name__)


class CrawlPageService:
    def __init__(self, repository: CrawlPageRepository) -> None:
        self._repository = repository

    async def create(
        self,
        crawl_job_id: UUID,
        url: str,
        is_root: bool,
        html_content: str,
        markdown_content: str,
        content_summary: str | None,
        hash_content: str,
        cleaned_markdown_content: str | None = None,
        hash_content_at_cleaning: str | None = None,
    ) -> CrawlPage:
        content_summary = content_summary if content_summary and content_summary.strip() else None
        now = datetime.now(timezone.utc)
        crawl_page = CrawlPage(
            id=uuid7(),
            crawl_job_id=crawl_job_id,
            url=url,
            is_root=is_root,
            html_content=html_content,
            markdown_content=markdown_content,
            content_summary=content_summary,
            hash_content=hash_content,
            first_seen_at=now,
            last_seen_at=now,
            last_changed_at=now,
            version=0,
            created_at=now,
            updated_at=now,
            cleaned_markdown_content=cleaned_markdown_content,
            hash_content_at_cleaning=hash_content_at_cleaning,
        )
        return await self._repository.create(crawl_page)

    async def update(self, crawl_page: CrawlPage) -> CrawlPage:
        return await self._repository.update(crawl_page)

    async def process(
        self,
        crawl_job_id: UUID,
        url: str,
        is_root: bool,
        html_content: str,
        markdown_content: str,
        content_summary: str | None,
        hash_content: str,
    ) -> CrawlPage | None:
        content_summary = content_summary if content_summary and content_summary.strip() else None
        if not markdown_content or not markdown_content.strip():
            return None

        if should_skip_url(url):
            logger.debug("Skipping URL by pattern: %s", url)
            return None

        normalized_url = normalize_url(url)
        existing = await self._repository.find_by_job_and_url(crawl_job_id, normalized_url)
        if existing is None:
            if await self._repository.exists_by_job_and_hash(crawl_job_id, hash_content):
                logger.info("Skipping duplicate page %s (hash %s already exists for job %s)", normalized_url, hash_content[:12], crawl_job_id)
                return None
            return await self.create(
                crawl_job_id=crawl_job_id,
                url=normalized_url,
                is_root=is_root,
                html_content=html_content,
                markdown_content=markdown_content,
                content_summary=content_summary,
                hash_content=hash_content,
            )

        if existing.hash_content == hash_content:
            existing.mark_as_seen()
            return await self.update(existing)

        existing.update(
            html_content=html_content,
            markdown_content=markdown_content,
            content_summary=content_summary,
            hash_content=hash_content,
        )
        return await self.update(existing)

    async def find_keys(self, crawl_job_id: UUID) -> list[CrawlPageKey]:
        return await self._repository.find_keys_by_job(crawl_job_id)

    async def create_document(
        self,
        crawl_job_id: UUID,
        url: str,
        markdown_content: str,
        content_summary: str | None,
        hash_content: str,
    ) -> CrawlPage:
        """Documents have no HTML, so they are stored as already cleaned and the API skips HtmlCleaner."""
        return await self.create(
            crawl_job_id=crawl_job_id,
            url=url,
            is_root=False,
            html_content="",
            markdown_content=markdown_content,
            content_summary=content_summary,
            hash_content=hash_content,
            cleaned_markdown_content=markdown_content,
            hash_content_at_cleaning=hash_content,
        )

    async def update_document(
        self,
        crawl_page_id: UUID,
        markdown_content: str,
        content_summary: str | None,
        hash_content: str,
    ) -> bool:
        """Returns True when the content changed, False when the document was only marked as seen."""
        existing = await self._get_by_id(crawl_page_id)
        if existing.hash_content == hash_content:
            existing.mark_as_seen()
            await self.update(existing)
            return False

        content_summary = content_summary if content_summary and content_summary.strip() else None
        existing.update_document(
            markdown_content=markdown_content,
            content_summary=content_summary,
            hash_content=hash_content,
        )
        await self._repository.update_document(existing)
        return True

    async def mark_as_seen(self, crawl_page_id: UUID) -> None:
        existing = await self._get_by_id(crawl_page_id)
        existing.mark_as_seen()
        await self.update(existing)

    async def _get_by_id(self, crawl_page_id: UUID) -> CrawlPage:
        crawl_page = await self._repository.find_by_id(crawl_page_id)
        if crawl_page is None:
            raise ValueError(f"Crawl page {crawl_page_id} not found")
        return crawl_page


def get_crawl_page_service(
    repository: CrawlPageRepository | None = None,
) -> CrawlPageService:
    repository = repository or get_crawl_page_repository()
    return CrawlPageService(repository)
