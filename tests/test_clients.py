import asyncio
import uuid
from types import SimpleNamespace

from app.clients import CLIENTS, find_client, mestocernosice
from app.document.formats import DocumentFormat
from app.document.links import DocumentLink
from app.service.crawler_service import CrawlerService


def test_finds_a_client_by_any_of_its_users():
    for user_id in mestocernosice.USER_IDS:
        assert find_client(user_id) is mestocernosice


def test_other_users_have_no_client():
    assert find_client(uuid.uuid4()) is None


def test_a_user_belongs_to_one_client_only():
    user_ids = [user_id for client in CLIENTS for user_id in client.USER_IDS]

    assert len(user_ids) == len(set(user_ids))


def test_every_client_has_what_the_crawler_needs():
    for client in CLIENTS:
        assert client.USER_IDS
        assert client.MAX_DOCUMENTS > 0
        assert client.SECONDS_BETWEEN_PAGES > 0
        assert callable(client.skip_page)
        assert callable(client.keep_document)


class FakeDocumentCrawler:
    async def crawl(self, crawl_job_id, links, max_documents=None):
        self.links = links
        self.max_documents = max_documents


def crawl_documents(user_id, links) -> FakeDocumentCrawler:
    document_crawler = FakeDocumentCrawler()
    service = CrawlerService(None, None, None, document_crawler)
    asyncio.run(service._crawl_documents(SimpleNamespace(id=uuid.uuid4()), find_client(user_id), links))
    return document_crawler


def test_the_crawler_applies_the_exceptions_of_the_client_only():
    old_minutes = DocumentLink(
        "https://www.mestocernosice.cz/zapis_2010.pdf",
        DocumentFormat.PDF,
        source_pages={"https://www.mestocernosice.cz/samosprava/vedeni-mesta/rada-mesta"},
    )
    price_list = DocumentLink("https://www.mestocernosice.cz/cenik.pdf", DocumentFormat.PDF)

    for_client = crawl_documents(next(iter(mestocernosice.USER_IDS)), [old_minutes, price_list])
    for_others = crawl_documents(uuid.uuid4(), [old_minutes, price_list])

    assert for_client.links == [price_list]
    assert for_client.max_documents == mestocernosice.MAX_DOCUMENTS
    assert for_others.links == [old_minutes, price_list]
    assert for_others.max_documents is None
