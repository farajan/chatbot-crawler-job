import asyncio

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig
from crawl4ai.deep_crawling import BFSDeepCrawlStrategy

from app.service.crawler_service import _LimitedCrawler


def test_the_crawler_crawls_at_most_the_given_pages_at_once(monkeypatch):
    dispatchers = []

    async def arun_many(self, urls, config=None, dispatcher=None, **kwargs):
        dispatchers.append(dispatcher)

    monkeypatch.setattr(AsyncWebCrawler, "arun_many", arun_many)

    asyncio.run(_LimitedCrawler(parallel_pages=5).arun_many(["https://example.com/"]))

    assert dispatchers[0].max_session_permit == 5
    assert dispatchers[0].rate_limiter is not None


def test_the_deep_crawl_of_crawl4ai_crawls_through_arun_many():
    """_LimitedCrawler relies on it; when this fails after upgrading crawl4ai, the limit no longer applies."""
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
