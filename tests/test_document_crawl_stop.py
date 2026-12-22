"""
The document pass stops downloading after a run of temporary failures (the site is down) and keeps the stored
documents fresh instead; it downloads only what the client rules keep. Download and storage are replaced by fakes;
no network, no database.
"""
import asyncio
import uuid

from app.client.rules import DocumentRules
from app.db.crawl_page_repository import CrawlPageKey
from app.document.extraction.model import ExtractionLimits
from app.document.formats import DocumentFormat
from app.document.links import DocumentLink
from app.exception.document_exceptions import DownloadError
from app.service.document_crawler_service import DocumentCrawlerService, DocumentCrawlSettings

JOB_ID = uuid.uuid4()
SITE_DOWN = DownloadError("request failed: ConnectError('')", transient=True)
NOT_FOUND = DownloadError("HTTP 404", transient=False)


class FakeCrawlPages:
    def __init__(self, stored: list[CrawlPageKey]) -> None:
        self.stored = stored
        self.seen: list[uuid.UUID] = []

    async def find_keys(self, crawl_job_id):
        return self.stored

    async def mark_as_seen(self, crawl_page_id):
        self.seen.append(crawl_page_id)


def link(name: str, *pages: str) -> DocumentLink:
    return DocumentLink(url=f"https://example.com/{name}.pdf", format=DocumentFormat.PDF, source_pages=pages)


def crawl(links, answers, crawl_pages, max_failures_in_row=3, rules=DocumentRules()):
    """answers: what the download of each link gives, in order; returns the URLs that were downloaded."""
    settings = DocumentCrawlSettings(
        max_documents=1000,
        max_failures_in_row=max_failures_in_row,
        total_timeout_seconds=3600,
        document_timeout_seconds=60,
        max_document_bytes=1024,
        max_unpacked_bytes=1024,
        extraction=ExtractionLimits(max_pages=100, max_table_rows=2000, max_characters=200_000),
    )
    service = DocumentCrawlerService(crawl_pages, settings)
    downloaded = []
    remaining_answers = iter(answers)

    async def fake_fetch(link, downloader, deadline):
        downloaded.append(link.url)
        answer = next(remaining_answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    service._fetch = fake_fetch
    asyncio.run(service.crawl(JOB_ID, links, rules))
    return downloaded


def test_downloads_stop_after_failures_in_row_and_stored_documents_stay_fresh():
    stored = CrawlPageKey(uuid.uuid4(), "https://example.com/stored.pdf", "hash")
    crawl_pages = FakeCrawlPages([stored])
    links = [link("a"), link("b"), link("c"), link("d"), link("stored")]

    downloaded = crawl(links, [SITE_DOWN] * 3, crawl_pages)

    assert downloaded == [link("a").url, link("b").url, link("c").url]
    assert crawl_pages.seen == [stored.id]


def test_a_response_from_the_site_resets_the_count():
    crawl_pages = FakeCrawlPages([])
    links = [link(name) for name in "abcdef"]

    downloaded = crawl(links, [SITE_DOWN, SITE_DOWN, NOT_FOUND, SITE_DOWN, SITE_DOWN, SITE_DOWN], crawl_pages)

    assert len(downloaded) == 6


def test_only_documents_kept_by_the_client_rules_are_downloaded_up_to_their_limit():
    crawl_pages = FakeCrawlPages([])
    links = [
        link("old", "https://example.com/archiv"),
        link("a", "https://example.com/cenik"),
        link("b", "https://example.com/cenik"),
        link("c", "https://example.com/cenik"),
    ]
    rules = DocumentRules(max_documents=2, exclude_pages=["example.com/archiv*"])

    downloaded = crawl(links, [NOT_FOUND] * 2, crawl_pages, rules=rules)

    assert downloaded == [link("a").url, link("b").url]
