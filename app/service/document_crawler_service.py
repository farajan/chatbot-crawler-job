"""
Second crawl pass: download documents (PDF) linked from crawled pages and store their text as crawl pages.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
from collections import Counter
from uuid import UUID

from app.config import USER_AGENT, get_settings
from app.db.crawl_page_repository import CrawlPageKey
from app.service.crawl_page_service import CrawlPageService, get_crawl_page_service
from app.service.document_downloader import DocumentDownloader, DocumentDownloadError
from app.service.pdf_extractor import PdfExtractionError, extract_pdf
from app.service.url_utils import normalize_url

logger = logging.getLogger("crawler")

# The API truncates the summary to 8000 tokens before embedding it
DOCUMENT_SUMMARY_MAX_CHARS = 20_000


class _ExistingPages:
    """
    Stored documents keep their original URL, so they are matched by normalized URL
    (a link may differ between runs in www., scheme, letter case or tracking params) and by content hash.
    """

    def __init__(self, keys: list[CrawlPageKey]) -> None:
        self._by_url = {normalize_url(key.url): key.id for key in keys}
        self._by_hash = {key.hash_content: key.id for key in keys}

    def find_by_url(self, url: str) -> UUID | None:
        return self._by_url.get(normalize_url(url))

    def find_by_hash(self, hash_content: str) -> UUID | None:
        return self._by_hash.get(hash_content)

    def add(self, crawl_page_id: UUID, url: str, hash_content: str) -> None:
        self._by_url[normalize_url(url)] = crawl_page_id
        self._by_hash[hash_content] = crawl_page_id


class DocumentCrawlerService:
    def __init__(self, crawl_page_service: CrawlPageService) -> None:
        self._crawl_page_service = crawl_page_service

    async def crawl(self, crawl_job_id: UUID, urls: list[str]) -> None:
        settings = get_settings()
        stats: Counter[str] = Counter(found=len(urls))
        logger.info("Job %s | found %s document links", crawl_job_id, len(urls))
        if not urls:
            return

        loop = asyncio.get_running_loop()
        deadline = loop.time() + settings.documents_total_timeout_seconds
        existing = _ExistingPages(await self._crawl_page_service.find_keys(crawl_job_id))

        async with DocumentDownloader(
            user_agent=USER_AGENT,
            max_bytes=settings.max_document_bytes,
            timeout_seconds=settings.document_timeout_seconds,
        ) as downloader:
            for index, url in enumerate(urls):
                existing_id = existing.find_by_url(url)
                remaining = deadline - loop.time()
                if index >= settings.max_documents or remaining <= 0:
                    # Still linked from the site, so a stored version must not go stale
                    stats["skipped_limit"] += 1
                    if existing_id is not None:
                        await self._crawl_page_service.mark_as_seen(existing_id)
                        stats["seen"] += 1
                    continue

                try:
                    outcome = await self._process(
                        crawl_job_id=crawl_job_id,
                        url=url,
                        existing_id=existing_id,
                        existing=existing,
                        downloader=downloader,
                        timeout=min(settings.document_timeout_seconds, remaining),
                        max_pages=settings.max_document_pages,
                    )
                    stats[outcome] += 1
                except (DocumentDownloadError, PdfExtractionError, asyncio.TimeoutError) as e:
                    transient = isinstance(e, asyncio.TimeoutError) or getattr(e, "transient", False)
                    await self._handle_failure(crawl_job_id, url, existing_id, transient, repr(e), stats)
                except Exception as e:
                    logger.exception("Job %s | unexpected error while processing document %s", crawl_job_id, url)
                    await self._handle_failure(crawl_job_id, url, existing_id, True, repr(e), stats)

        logger.info("Job %s | documents: %s", crawl_job_id, dict(stats))

    async def _process(
        self,
        crawl_job_id: UUID,
        url: str,
        existing_id: UUID | None,
        existing: _ExistingPages,
        downloader: DocumentDownloader,
        timeout: float,
        max_pages: int,
    ) -> str:
        document = await asyncio.wait_for(downloader.download(url), timeout=timeout)
        try:
            extracted = await asyncio.to_thread(extract_pdf, document.path, max_pages)
        finally:
            document.path.unlink(missing_ok=True)

        if not extracted.text:
            raise PdfExtractionError("no text (scanned document?)")
        if extracted.extracted_pages < extracted.total_pages:
            logger.warning(
                "Job %s | document %s has %s pages, extracted first %s",
                crawl_job_id,
                url,
                extracted.total_pages,
                extracted.extracted_pages,
            )

        markdown_content = extracted.text
        hash_content = hashlib.sha256(markdown_content.encode("utf-8")).hexdigest()
        content_summary = _build_summary(extracted.title, markdown_content)

        if existing_id is not None:
            changed = await self._crawl_page_service.update_document(
                crawl_page_id=existing_id,
                markdown_content=markdown_content,
                content_summary=content_summary,
                hash_content=hash_content,
            )
            outcome = "updated" if changed else "seen"
        elif (duplicate_id := existing.find_by_hash(hash_content)) is not None:
            # Same document under another URL; mark it seen instead of skipping, otherwise it would go stale
            await self._crawl_page_service.mark_as_seen(duplicate_id)
            outcome = "seen"
        else:
            crawl_page = await self._crawl_page_service.create_document(
                crawl_job_id=crawl_job_id,
                url=url,
                markdown_content=markdown_content,
                content_summary=content_summary,
                hash_content=hash_content,
            )
            existing.add(crawl_page.id, url, hash_content)
            outcome = "created"

        logger.info(
            "Job %s | document %s -> %s (pages=%s, size=%s, len=%s)",
            crawl_job_id,
            url,
            outcome,
            extracted.extracted_pages,
            document.size,
            len(markdown_content),
        )
        return outcome

    async def _handle_failure(
        self,
        crawl_job_id: UUID,
        url: str,
        existing_id: UUID | None,
        transient: bool,
        reason: str,
        stats: Counter[str],
    ) -> None:
        logger.warning(
            "Job %s | document %s failed (%s): %s",
            crawl_job_id,
            url,
            "transient" if transient else "permanent",
            reason,
        )
        stats["failed_transient" if transient else "failed_permanent"] += 1
        # A temporary failure does not mean the document disappeared; keep the stored version fresh.
        # After a permanent failure it goes stale on its own via last_seen_at.
        if transient and existing_id is not None:
            await self._crawl_page_service.mark_as_seen(existing_id)
            stats["seen"] += 1


def _build_summary(title: str | None, text: str) -> str:
    excerpt = text[:DOCUMENT_SUMMARY_MAX_CHARS]
    return f"{title}\n\n{excerpt}" if title else excerpt


def get_document_crawler_service(crawl_page_service: CrawlPageService | None = None) -> DocumentCrawlerService:
    return DocumentCrawlerService(crawl_page_service=crawl_page_service or get_crawl_page_service())
