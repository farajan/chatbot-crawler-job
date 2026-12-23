"""
Crawler service layer handling crawl orchestration and persistence.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from dataclasses import dataclass
from datetime import date
from types import ModuleType
from typing import AsyncGenerator, Awaitable, Callable, List, Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from crawl4ai import (
    AsyncWebCrawler,
    BaseDispatcher,
    BrowserConfig,
    CrawlerRunConfig,
    CrawlResult,
    MemoryAdaptiveDispatcher,
    RateLimiter,
)
from crawl4ai.content_filter_strategy import PruningContentFilter
from crawl4ai.deep_crawling import BFSDeepCrawlStrategy
from crawl4ai.deep_crawling.filters import DomainFilter, FilterChain, URLFilter, URLPatternFilter
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
from crawl4ai.utils import normalize_url_for_deep_crawl

from app.clients import find_client
from app.config import USER_AGENT, get_settings
from app.service.url_utils import should_skip_url
from app.db.db import database
from app.domin.crawl_job import CrawlJob, CrawlJobState
from app.service.crawl_job_finder_service import get_crawl_job_finder_service, CrawlJobFinderService
from app.service.crawl_job_service import CrawlJobService, get_crawl_job_service
from app.service.crawl_page_service import CrawlPageService, get_crawl_page_service
from app.document.formats import DOCUMENT_EXTENSIONS
from app.document.links import DocumentLink, DocumentLinkCollector
from app.service.document_crawler_service import DocumentCrawlerService, get_document_crawler_service


logger = logging.getLogger("crawler")

BLOCKED_ASSET_EXTENSIONS = (
    "jpg",
    "jpeg",
    "png",
    "gif",
    "bmp",
    "webp",
    "svg",
    "ico",
    "tiff",
    "tif",
    "avif",
    "heic",
    "mp4",
    "avi",
    "mov",
    "wmv",
    "flv",
    "webm",
    "mkv",
    "m4v",
    "3gp",
    "ogv",
    "pdf",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "ppt",
    "pptx",
    "txt",
    "rtf",
    "odt",
    "ods",
    "odp",
    "vcf",
    "mp3",
    "wav",
    "flac",
    "aac",
    "ogg",
    "wma",
    "m4a",
    "zip",
    "rar",
    "7z",
    "tar",
    "gz",
    "bz2",
    "xz",
    "cdr",
    "ai",
)

# Supported documents are downloaded by the second pass, never opened in the browser
_DOCUMENT_EXTENSIONS = tuple(extension.removeprefix(".") for extension in DOCUMENT_EXTENSIONS)
_BLOCKED_EXTENSIONS = tuple(dict.fromkeys(BLOCKED_ASSET_EXTENSIONS + _DOCUMENT_EXTENSIONS))

_asset_ext_pattern = "|".join(_BLOCKED_EXTENSIONS)
# Block if extension is on the path, inside a query value, or the endpoint name
# is a common binary handler (e.g., image.php?img=123 with no extension).
BLOCKED_ASSET_REGEX = re.compile(
    rf"(?ix)"  # Ignore case, allow verbose for clarity
    rf"("  # start group
    rf"(?:/|^)[^/?#]+\.({_asset_ext_pattern})(?:$|[?#])"  # direct path extension
    rf"|"  # or query param carries a filename with extension
    rf"=[^&#?]+\.({_asset_ext_pattern})(?:$|[&#])"
    rf"|"  # or binary-ish handler endpoints without extension
    rf"(?:^|/)[^/?#]*(?:image|img|photo|picture|vcard|evt_file)\.php(?:$|[?#])"
    rf"|"  # or query param clearly referencing an image id
    rf"[?&](?:img|image|photo|picture|vcard|vcf|file)=[^&#]+"
    rf")"
)


# The chatbot reads only text: images would load the crawled site for nothing
_BROWSER_WITHOUT_IMAGES = BrowserConfig(extra_args=["--blink-settings=imagesEnabled=false"])

# A site that is down gets time to recover instead of more requests
_FAILED_PAGES_BEFORE_PAUSE = 10
_PAUSE_SECONDS = 5 * 60
_MAX_SECONDS_DOWN = 60 * 60


class SkipFilter(URLFilter):
    """Rejects the URLs that the given function skips."""

    def __init__(self, skip: Callable[[str], bool]) -> None:
        super().__init__()
        self._skip = skip

    def apply(self, url: str) -> bool:
        return not self._skip(url)


@dataclass(frozen=True)
class CrawlConfig:
    max_depth: int
    max_pages: int
    include_external: bool = False
    allowed_domains: Optional[List[str]] = None
    url_patterns: Optional[List[str]] = None
    stream: bool = True
    verbose: bool = False


def _normalize_html(html: str) -> str:
    """
    Remove dynamic/script content and collapse whitespace for stable storage/hash.
    """
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()

    normalized = re.sub(r"\s+", " ", str(soup))
    return normalized.strip()


def _build_filter_chain(
    url: str,
    crawl_config: CrawlConfig,
    client: ModuleType | None,
) -> Optional[FilterChain]:
    filters: List[URLFilter] = []

    # 1) Domain filtering (only if we don't want externals)
    if not crawl_config.include_external:
        seed_host = (urlparse(str(url)).hostname or "").lower()

        # If user provided allowed_domains explicitly, respect it as-is (but normalize)
        if crawl_config.allowed_domains:
            allowed_domains = [d.lower() for d in crawl_config.allowed_domains]
        else:
            # Otherwise derive allowlist from seed host and ALWAYS include both www/non-www variants
            allowed_domains_set = set()
            if seed_host:
                allowed_domains_set.add(seed_host)
                if seed_host.startswith("www."):
                    allowed_domains_set.add(seed_host.removeprefix("www."))
                else:
                    allowed_domains_set.add(f"www.{seed_host}")

            allowed_domains = sorted(allowed_domains_set) if allowed_domains_set else None

        if allowed_domains:
            filters.append(
                DomainFilter(
                    allowed_domains=allowed_domains,
                    blocked_domains=None,
                )
            )

    # 2) Optional URL patterns (allowlist/denylist by user config)
    if crawl_config.url_patterns:
        filters.append(URLPatternFilter(patterns=crawl_config.url_patterns))

    # 3) Skip well-known junk URLs (login, feeds, search, print views, …)
    filters.append(SkipFilter(should_skip_url))

    # 4) Skip the pages the client does not want crawled (app/clients/)
    if client is not None:
        filters.append(SkipFilter(client.skip_page))

    # 5) Always block obvious binary assets by extension/handlers
    # reverse=True => block matching patterns
    filters.append(URLPatternFilter(patterns=[BLOCKED_ASSET_REGEX], reverse=True))

    return FilterChain(filters) if filters else None


class CrawlerService:
    def __init__(
        self,
        crawl_job_service: CrawlJobService,
        crawl_job_finder_service: CrawlJobFinderService,
        crawl_page_service: CrawlPageService,
        document_crawler_service: DocumentCrawlerService,
    ) -> None:
        self._crawl_job_service = crawl_job_service
        self._crawl_job_finder_service = crawl_job_finder_service
        self._crawl_page_service = crawl_page_service
        self._document_crawler_service = document_crawler_service

    async def crawl_site(self) -> None:
        settings = get_settings()
        await database.connect()
        crawl_job = await self._crawl_job_finder_service.get_by_id_and_state(
            crawl_job_id=settings.crawl_job_id,
            state=CrawlJobState.PENDING,
        )
        await self._crawl_job_service.mark_as_crawling(crawl_job)
        client = find_client(crawl_job.user_id)

        crawl_config = CrawlConfig(
            max_depth=settings.max_depth,
            max_pages=settings.max_pages,
        )
        filter_chain = _build_filter_chain(url=crawl_job.url, crawl_config=crawl_config, client=client)
        strategy = BFSDeepCrawlStrategy(
            max_depth=crawl_config.max_depth,
            include_external=crawl_config.include_external,
            max_pages=crawl_config.max_pages,
            filter_chain=filter_chain,
        )
        config = CrawlerRunConfig(
            deep_crawl_strategy=strategy,
            stream=crawl_config.stream,
            verbose=crawl_config.verbose,
            check_robots_txt=True,
            user_agent=USER_AGENT,
            word_count_threshold=20,
            exclude_external_links=False,
            remove_overlay_elements=True,
            # css_selector="main, article, [role='main'], .content, #content",
            # excluded_tags=["nav", "header", "footer", "aside"],
            excluded_tags=["aside"],
            markdown_generator=DefaultMarkdownGenerator(
                content_filter=PruningContentFilter(
                    threshold=0.48,
                    threshold_type="dynamic",
                    min_word_threshold=5,
                ),
                options={"ignore_links": True},
            ),
        )

        total_pages = 0
        seed_url = str(crawl_job.url)
        normalized_seed_url = normalize_url_for_deep_crawl(seed_url, seed_url) or seed_url
        # A non-recursive job crawls only the given page, without the documents it links to
        crawl_documents = settings.crawl_documents and crawl_config.max_pages > 1
        document_links = DocumentLinkCollector()

        if client is None:
            web_crawler = AsyncWebCrawler(config=_BROWSER_WITHOUT_IMAGES)
        else:  # a client spares its site by its own pace (app/clients/)
            logger.info(
                "Job %s | %s crawls one page at a time, at most one every %s s",
                crawl_job.id,
                client.__name__,
                client.SECONDS_BETWEEN_PAGES,
            )
            web_crawler = _PacedCrawler(_BROWSER_WITHOUT_IMAGES, client.SECONDS_BETWEEN_PAGES)

        try:
            async with web_crawler as crawler:
                crawl_results = await crawler.arun(normalized_seed_url, config=config)

                async def process_result(result) -> None:
                    nonlocal total_pages
                    is_root = total_pages == 0
                    total_pages += 1
                    html_content = (
                        getattr(result, "html", None)
                        or getattr(result, "cleaned_html", "")
                        or ""
                    )
                    md_result = result.markdown
                    full_markdown = md_result.raw_markdown if md_result else ""
                    content_summary = md_result.fit_markdown if md_result else None
                    normalized_html = _normalize_html(html_content) if html_content else ""
                    hash_content = hashlib.sha256(normalized_html.encode("utf-8")).hexdigest()
                    depth = int(result.metadata.get("depth", 0)) if result.metadata else 0
                    if crawl_documents:
                        document_links.add_links_from(result)

                    await self._crawl_page_service.process(
                        crawl_job_id=crawl_job.id,
                        url=result.url,
                        is_root=is_root,
                        html_content=normalized_html,
                        markdown_content=full_markdown,
                        content_summary=content_summary,
                        hash_content=hash_content,
                    )
                    logger.info(
                        "Job %s | crawled %s -> status=%s depth=%s (len=%s)",
                        crawl_job.id,
                        result.url,
                        result.status_code,
                        depth,
                        len(full_markdown),
                    )

                if crawl_config.stream:
                    await _process_pages_waiting_out_outages(crawl_job, crawl_results, process_result)
                else:
                    for page in crawl_results:
                        await process_result(page)

            # After the browser is closed; documents are downloaded over plain HTTP
            if crawl_documents:
                await self._crawl_documents(crawl_job, client, document_links.links)

            await self._crawl_job_service.mark_as_crawled(crawl_job)
        except Exception:
            try:
                await self._crawl_job_service.mark_as_failed(crawl_job)
            except Exception:  # pragma: no cover - defensive logging
                logger.exception("Failed to update crawl_job %s after error", crawl_job.id)
            raise

    async def _crawl_documents(self, crawl_job: CrawlJob, client: ModuleType | None, links: list[DocumentLink]) -> None:
        """Documents are an addition to the page crawl: their failure must not fail the job."""
        try:
            max_documents = None
            if client is not None:
                today = date.today()
                kept = [link for link in links if client.keep_document(link, today)]
                logger.info(
                    "Job %s | %s keeps %s of %s document links", crawl_job.id, client.__name__, len(kept), len(links)
                )
                links, max_documents = kept, client.MAX_DOCUMENTS

            await self._document_crawler_service.crawl(crawl_job.id, links, max_documents)
        except Exception:
            logger.exception("Job %s | document crawl failed, the crawled pages are kept", crawl_job.id)


async def _process_pages_waiting_out_outages(
    crawl_job: CrawlJob,
    pages: AsyncGenerator[CrawlResult, None],
    process_page: Callable[[CrawlResult], Awaitable[None]],
) -> None:
    """Processes the crawled pages; pauses the crawl while the site is down and ends it when the site stays down."""
    site = _SiteWatch()
    async for page in pages:
        await process_page(page)
        site.record(page)

        if site.is_down_too_long():
            logger.error(
                "Job %s | the site has been down for %s s, crawling of pages ends", crawl_job.id, _MAX_SECONDS_DOWN
            )
            # Closed here: crawl4ai resets a context variable on closing, which fails outside this task
            await pages.aclose()
            return

        if site.needs_pause():
            logger.warning(
                "Job %s | %s pages in a row failed, waiting %s s for the site",
                crawl_job.id,
                site.failed_in_row,
                _PAUSE_SECONDS,
            )
            await asyncio.sleep(_PAUSE_SECONDS)


class _SiteWatch:
    """Keeps track of whether the crawled site is down.

    A page fails when crawl4ai got no HTTP status (no answer, a timeout or another crawl error) or a server error
    (5xx); any other status, even 404, means the site is up. Pages that were already being crawled during a pause
    count too, so with many pages at once a second pause may follow right after the first."""

    def __init__(self) -> None:
        self.failed_in_row = 0
        self._last_success = time.monotonic()

    def record(self, page: CrawlResult) -> None:
        if page.status_code is not None and page.status_code < 500:
            self.failed_in_row = 0
            self._last_success = time.monotonic()
        else:
            self.failed_in_row += 1

    def needs_pause(self) -> bool:
        """After every _FAILED_PAGES_BEFORE_PAUSE failed pages in a row; the site may be back after a while."""
        return self.failed_in_row > 0 and self.failed_in_row % _FAILED_PAGES_BEFORE_PAUSE == 0

    def is_down_too_long(self) -> bool:
        """No page has succeeded for _MAX_SECONDS_DOWN."""
        return time.monotonic() - self._last_success >= _MAX_SECONDS_DOWN


class _PacedCrawler(AsyncWebCrawler):
    """Crawls one page at a time and starts at most one page every seconds_between_pages; a page that takes longer
    is followed right away.

    crawl4ai crawls 20 pages at once, 1 to 3 s apart. Pages waiting for its RateLimiter together also start
    together, so only one page at a time really lowers the rate.

    The deep crawl of crawl4ai takes no dispatcher of its own; it crawls each level of the site with arun_many,
    so this crawler gives every such call crawl4ai's default dispatcher with this pace. The RateLimiter is shared
    by all levels, so the pace also holds between them."""

    def __init__(self, browser_config: BrowserConfig, seconds_between_pages: float) -> None:
        super().__init__(config=browser_config)
        self._rate_limiter = RateLimiter(base_delay=(seconds_between_pages, seconds_between_pages))

    async def arun_many(
        self,
        urls: list[str],
        config: CrawlerRunConfig | None = None,
        dispatcher: BaseDispatcher | None = None,
        **kwargs,
    ):
        dispatcher = dispatcher or MemoryAdaptiveDispatcher(max_session_permit=1, rate_limiter=self._rate_limiter)
        return await super().arun_many(urls, config=config, dispatcher=dispatcher, **kwargs)


def get_crawler_service(
    crawl_job_service: CrawlJobService | None = None,
    crawl_job_finder_service: CrawlJobFinderService | None = None,
    crawl_page_service: CrawlPageService | None = None,
    document_crawler_service: DocumentCrawlerService | None = None,
) -> CrawlerService:
    crawl_page_service = crawl_page_service or get_crawl_page_service()
    return CrawlerService(
        crawl_job_service=crawl_job_service or get_crawl_job_service(),
        crawl_job_finder_service=crawl_job_finder_service or get_crawl_job_finder_service(),
        crawl_page_service=crawl_page_service,
        document_crawler_service=document_crawler_service or get_document_crawler_service(crawl_page_service),
    )
