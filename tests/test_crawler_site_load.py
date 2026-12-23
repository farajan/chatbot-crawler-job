"""How the crawler spares the crawled site: its pace, no images, skipped pages and waiting for a site that is down."""
import asyncio
from types import SimpleNamespace

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig
from crawl4ai.deep_crawling import BFSDeepCrawlStrategy

from app.clients import mestocernosice
from app.service import crawler_service
from app.service.crawler_service import (
    _BROWSER_WITHOUT_IMAGES,
    CrawlConfig,
    _PacedCrawler,
    _SiteWatch,
    _build_filter_chain,
    _process_pages_waiting_out_outages,
)


def test_the_crawler_keeps_the_pace_of_the_client(monkeypatch):
    dispatchers = []

    async def arun_many(self, urls, config=None, dispatcher=None, **kwargs):
        dispatchers.append(dispatcher)

    monkeypatch.setattr(AsyncWebCrawler, "arun_many", arun_many)

    crawler = _PacedCrawler(_BROWSER_WITHOUT_IMAGES, seconds_between_pages=4)
    asyncio.run(crawler.arun_many(["https://example.com/"]))
    asyncio.run(crawler.arun_many(["https://example.com/next-level"]))

    assert crawler.browser_config is _BROWSER_WITHOUT_IMAGES
    assert dispatchers[0].max_session_permit == 1
    assert dispatchers[0].rate_limiter.base_delay == (4, 4)
    # Shared by the levels of the deep crawl, so the pace holds between them too
    assert dispatchers[1].rate_limiter is dispatchers[0].rate_limiter


def test_the_deep_crawl_of_crawl4ai_crawls_through_arun_many():
    """_PacedCrawler relies on it; when this fails after upgrading crawl4ai, the pace no longer applies."""
    crawled = []

    class FakeCrawler:
        async def arun_many(self, urls, config=None, **kwargs):
            crawled.extend(urls)

            async def no_results():
                return
                yield

            return no_results()

    async def deep_crawl():
        strategy = BFSDeepCrawlStrategy(max_depth=1)
        # Streamed, as the crawler does
        results = await strategy.arun("https://example.com/", FakeCrawler(), CrawlerRunConfig(stream=True))
        return [result async for result in results]

    asyncio.run(deep_crawl())

    assert crawled == ["https://example.com/"]


def test_the_browser_does_not_load_images_but_runs_javascript():
    assert "--blink-settings=imagesEnabled=false" in _BROWSER_WITHOUT_IMAGES.extra_args
    # text_mode would turn off JavaScript too, and pages built by it would come out empty
    assert not _BROWSER_WITHOUT_IMAGES.text_mode


def test_the_pages_a_client_skips_are_not_crawled():
    site = "https://www.mestocernosice.cz"
    chain = _build_filter_chain(site, CrawlConfig(max_depth=1, max_pages=10), mestocernosice)

    async def allowed(url):
        return await chain.apply(url)

    assert asyncio.run(allowed(f"{site}/urad/uredni-deska"))
    assert not asyncio.run(allowed(f"{site}/urad/uredni-deska?lang=cs&mapa-webu=1"))


ANSWERED = SimpleNamespace(status_code=200)
NOT_FOUND = SimpleNamespace(status_code=404)
UNANSWERED = SimpleNamespace(status_code=None)
SERVER_ERROR = SimpleNamespace(status_code=503)


class Clock:
    """Stands for time: a pause moves it on instead of waiting."""

    def __init__(self, monkeypatch):
        self.now = 0.0
        self.pauses = 0
        monkeypatch.setattr(crawler_service.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(crawler_service.asyncio, "sleep", self.sleep)

    async def sleep(self, seconds):
        self.pauses += 1
        self.now += seconds


def test_successful_pages_need_no_pause(monkeypatch):
    clock = Clock(monkeypatch)
    site = _SiteWatch()

    for page in [ANSWERED, NOT_FOUND] * 20:
        clock.now += 600
        site.record(page)
        assert not site.needs_pause()
        assert not site.is_down_too_long()


def test_every_tenth_failed_page_in_a_row_needs_a_pause(monkeypatch):
    Clock(monkeypatch)
    site = _SiteWatch()
    pauses = []

    for page in [UNANSWERED] * 9 + [SERVER_ERROR] + [ANSWERED] + [UNANSWERED] * 20:
        site.record(page)
        pauses.append(site.needs_pause())

    assert [i for i, pause in enumerate(pauses) if pause] == [9, 20, 30]


def test_the_site_is_down_too_long_after_an_hour_without_a_successful_page(monkeypatch):
    clock = Clock(monkeypatch)
    site = _SiteWatch()

    site.record(ANSWERED)
    clock.now += 59 * 60
    site.record(UNANSWERED)
    assert not site.is_down_too_long()

    clock.now += 60
    site.record(UNANSWERED)
    assert site.is_down_too_long()

    site.record(ANSWERED)
    assert not site.is_down_too_long()


class CrawledPages:
    """Stands for the stream of crawled pages."""

    def __init__(self, pages):
        self.pages = pages
        self.closed = False

    async def stream(self):
        try:
            for page in self.pages:
                yield page
        finally:
            self.closed = True


def process_pages(pages) -> list:
    processed = []

    async def process_page(page):
        processed.append(page)

    asyncio.run(_process_pages_waiting_out_outages(SimpleNamespace(id="job"), pages.stream(), process_page))
    return processed


def test_the_crawl_pauses_while_the_site_is_down_and_goes_on_when_it_is_back(monkeypatch):
    clock = Clock(monkeypatch)
    pages = CrawledPages([ANSWERED] + [UNANSWERED] * 10 + [ANSWERED] * 5)

    assert len(process_pages(pages)) == 16
    assert clock.pauses == 1


def test_the_crawl_ends_when_the_site_stays_down(monkeypatch):
    clock = Clock(monkeypatch)
    pages = CrawledPages([ANSWERED] + [UNANSWERED] * 200)

    processed = process_pages(pages)

    assert len(processed) == 1 + 12 * 10 + 1  # twelve pauses of 5 minutes make the hour, the next failed page ends it
    assert clock.pauses == 12
    assert pages.closed
