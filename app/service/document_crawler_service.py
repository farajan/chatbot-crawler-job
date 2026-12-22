"""
Second crawl pass: download the documents linked from crawled pages and store their text as crawl pages.

Runs after the page crawl. One failed document is logged and skipped. Only a long run of temporary failures
(the site is down or blocks us) stops the downloads, so that the site is not hit for hours in vain.
"""
from __future__ import annotations

import logging
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from uuid import UUID

from app.client.rules import DocumentRules
from app.config import USER_AGENT, get_settings
from app.db.crawl_page_repository import CrawlPageKey
from app.document.downloader import DocumentDownloader
from app.document.extraction.isolation import extract_in_child_process
from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.file_check import check_file
from app.document.link_filter import filter_links
from app.document.links import DocumentLink
from app.document.page_content import PageContent, to_page_content
from app.document.storage_decision import KnownDocuments, StorageAction, StorageDecision, decide_storage
from app.exception.document_exceptions import DocumentError
from app.service.crawl_page_service import CrawlPageService, get_crawl_page_service

logger = logging.getLogger("crawler")


@dataclass(frozen=True)
class DocumentCrawlSettings:
    max_documents: int
    max_failures_in_row: int  # temporary failures in a row that stop the downloads
    total_timeout_seconds: float
    document_timeout_seconds: float
    max_document_bytes: int
    max_unpacked_bytes: int
    extraction: ExtractionLimits


class Outcome(StrEnum):
    CREATED = "created"
    UPDATED = "updated"
    SEEN = "seen"
    SKIPPED_LIMIT = "skipped_limit"
    FAILED_TRANSIENT = "failed_transient"
    FAILED_PERMANENT = "failed_permanent"


@dataclass(frozen=True)
class DocumentResult:
    outcome: Outcome
    stored_page: CrawlPageKey | None = None  # created or updated page, so that the run knows its new hash


class Deadline:
    """End of the time budget of the whole pass."""

    def __init__(self, at: float) -> None:
        self._at = at

    @classmethod
    def after(cls, seconds: float) -> Deadline:
        return cls(time.monotonic() + seconds)

    def passed(self) -> bool:
        return time.monotonic() >= self._at

    def timeout(self, max_seconds: float) -> float:
        """Time for the next step: at most max_seconds, never past the deadline."""
        return max(0.0, min(max_seconds, self._at - time.monotonic()))


class DocumentCrawlerService:
    def __init__(self, crawl_page_service: CrawlPageService, settings: DocumentCrawlSettings) -> None:
        self._crawl_page_service = crawl_page_service
        self._settings = settings

    async def crawl(self, crawl_job_id: UUID, links: list[DocumentLink], rules: DocumentRules) -> None:
        logger.info("Job %s | found %s document links", crawl_job_id, len(links))
        links = _apply_client_rules(crawl_job_id, links, rules)
        max_documents = rules.max_documents or self._settings.max_documents

        known = KnownDocuments(await self._crawl_page_service.find_keys(crawl_job_id))
        deadline = Deadline.after(self._settings.total_timeout_seconds)
        outcomes: Counter[Outcome] = Counter()

        # New documents first, so that a site with more documents than the limit is covered after a few refreshes
        links = sorted(links, key=lambda link: known.find_by_url(link.url) is not None)

        failures_in_row = 0

        async with DocumentDownloader(USER_AGENT, self._settings.max_document_bytes) as downloader:
            for index, link in enumerate(links):
                if self._stop_downloading(index, max_documents, deadline, failures_in_row):
                    result = await self._keep_fresh(known, link)
                else:
                    result = await self._crawl_document(crawl_job_id, link, known, downloader, deadline)
                    failures_in_row = failures_in_row + 1 if result.outcome is Outcome.FAILED_TRANSIENT else 0
                    if failures_in_row == self._settings.max_failures_in_row:
                        logger.error(
                            "Job %s | %s documents in a row failed for a temporary reason, the site is probably "
                            "down; the remaining documents are not downloaded",
                            crawl_job_id,
                            failures_in_row,
                        )

                if result.stored_page is not None:
                    known.add(result.stored_page)
                outcomes[result.outcome] += 1
                if result.outcome is not Outcome.SKIPPED_LIMIT:  # only counted, there may be thousands
                    logger.info("Job %s | document %s -> %s", crawl_job_id, link.url, result.outcome)

        summary = {str(outcome): count for outcome, count in outcomes.items()}
        logger.info("Job %s | documents: %s", crawl_job_id, summary)
        if has_high_failure_rate(outcomes):
            logger.error("Job %s | most documents failed for a temporary reason: %s", crawl_job_id, summary)

    def _stop_downloading(self, index: int, max_documents: int, deadline: Deadline, failures_in_row: int) -> bool:
        return (
            index >= max_documents
            or deadline.passed()
            or failures_in_row >= self._settings.max_failures_in_row
        )

    async def _crawl_document(
        self,
        crawl_job_id: UUID,
        link: DocumentLink,
        known: KnownDocuments,
        downloader: DocumentDownloader,
        deadline: Deadline,
    ) -> DocumentResult:
        try:
            document = await self._fetch(link, downloader, deadline)
            return await self._save(crawl_job_id, link, known, document)
        except DocumentError as error:
            return await self._handle_failure(crawl_job_id, link, known, error)
        except Exception as error:
            logger.exception("Job %s | unexpected error while processing document %s", crawl_job_id, link.url)
            return await self._handle_failure(crawl_job_id, link, known, DocumentError(repr(error), transient=True))

    async def _fetch(self, link: DocumentLink, downloader: DocumentDownloader, deadline: Deadline) -> ExtractedDocument:
        """Download and extraction get their own timeout each; neither runs past the deadline."""
        downloaded = await downloader.download(link.url, deadline.timeout(self._settings.document_timeout_seconds))
        try:
            document_format = check_file(downloaded, link.format, self._settings.max_unpacked_bytes)
            return await extract_in_child_process(
                downloaded.path,
                document_format,
                self._settings.extraction,
                deadline.timeout(self._settings.document_timeout_seconds),
            )
        finally:
            downloaded.path.unlink(missing_ok=True)

    async def _save(
        self,
        crawl_job_id: UUID,
        link: DocumentLink,
        known: KnownDocuments,
        document: ExtractedDocument,
    ) -> DocumentResult:
        if document.truncated:
            logger.warning("Job %s | document %s was shortened to fit the limits", crawl_job_id, link.url)
        content = to_page_content(document)
        decision = decide_storage(known, link.url, content.hash)
        return await self._store(crawl_job_id, link, content, decision)

    async def _store(
        self,
        crawl_job_id: UUID,
        link: DocumentLink,
        content: PageContent,
        decision: StorageDecision,
    ) -> DocumentResult:
        match decision.action:
            case StorageAction.CREATE:
                page = await self._crawl_page_service.create_document(crawl_job_id, link.url, content)
                return DocumentResult(Outcome.CREATED, CrawlPageKey(page.id, page.url, page.hash_content))
            case StorageAction.UPDATE:
                await self._crawl_page_service.update_document(decision.crawl_page_id, content)
                return DocumentResult(Outcome.UPDATED, CrawlPageKey(decision.crawl_page_id, link.url, content.hash))
            case StorageAction.MARK_SEEN:
                await self._crawl_page_service.mark_as_seen(decision.crawl_page_id)
                return DocumentResult(Outcome.SEEN)

    async def _keep_fresh(self, known: KnownDocuments, link: DocumentLink) -> DocumentResult:
        """Not downloaded (a limit), but still linked from the site: a stored version must not go stale."""
        existing = known.find_by_url(link.url)
        if existing is not None:
            await self._crawl_page_service.mark_as_seen(existing.id)
        return DocumentResult(Outcome.SKIPPED_LIMIT)

    async def _handle_failure(
        self,
        crawl_job_id: UUID,
        link: DocumentLink,
        known: KnownDocuments,
        error: DocumentError,
    ) -> DocumentResult:
        kind = "transient" if error.transient else "permanent"
        logger.warning("Job %s | document %s failed (%s): %s", crawl_job_id, link.url, kind, error)
        if not error.transient:
            # The document is gone or unreadable; a stored version goes stale on its own
            return DocumentResult(Outcome.FAILED_PERMANENT)

        # A temporary failure does not mean the document disappeared
        existing = known.find_by_url(link.url)
        if existing is not None:
            await self._crawl_page_service.mark_as_seen(existing.id)
        return DocumentResult(Outcome.FAILED_TRANSIENT)


def _apply_client_rules(crawl_job_id: UUID, links: list[DocumentLink], rules: DocumentRules) -> list[DocumentLink]:
    kept, skipped = filter_links(links, rules, date.today())
    if skipped:
        summary = {str(reason): count for reason, count in skipped.items()}
        logger.info("Job %s | client rules skipped %s document links: %s", crawl_job_id, skipped.total(), summary)
    return kept


def has_high_failure_rate(outcomes: Counter[Outcome]) -> bool:
    """
    More than half of the processed documents failed for a temporary reason (environment, network, a bug).
    Dead links and broken files are the website's problem, so they do not count.
    """
    processed = sum(count for outcome, count in outcomes.items() if outcome is not Outcome.SKIPPED_LIMIT)
    return processed > 0 and outcomes[Outcome.FAILED_TRANSIENT] * 2 > processed


def get_document_crawler_service(crawl_page_service: CrawlPageService | None = None) -> DocumentCrawlerService:
    settings = get_settings()
    return DocumentCrawlerService(
        crawl_page_service=crawl_page_service or get_crawl_page_service(),
        settings=DocumentCrawlSettings(
            max_documents=settings.max_documents,
            max_failures_in_row=settings.max_document_failures_in_row,
            total_timeout_seconds=settings.documents_total_timeout_seconds,
            document_timeout_seconds=settings.document_timeout_seconds,
            max_document_bytes=settings.max_document_bytes,
            max_unpacked_bytes=settings.max_document_unpacked_bytes,
            extraction=ExtractionLimits(
                max_pages=settings.max_document_pages,
                max_table_rows=settings.max_document_table_rows,
                max_characters=settings.max_document_characters,
            ),
        ),
    )
