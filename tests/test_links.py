from types import SimpleNamespace

from app.document.formats import DocumentFormat
from app.document.links import DocumentLink, DocumentLinkCollector


def _crawl_result(*hrefs: str) -> SimpleNamespace:
    return SimpleNamespace(url="https://example.com/", links={"internal": [{"href": href} for href in hrefs]})


def test_collects_document_links_only():
    collector = DocumentLinkCollector()
    collector.add_links_from(_crawl_result("https://example.com/cenik.pdf", "https://example.com/kontakt"))

    assert collector.links == [DocumentLink("https://example.com/cenik.pdf", DocumentFormat.PDF)]


def test_deduplicates_by_normalized_url_and_keeps_first_original():
    collector = DocumentLinkCollector()
    collector.add("https://www.example.com/Cenik.pdf?utm_source=newsletter")
    collector.add("http://example.com/Cenik.pdf")

    assert [link.url for link in collector.links] == ["https://www.example.com/Cenik.pdf?utm_source=newsletter"]


def test_drops_fragment():
    collector = DocumentLinkCollector()
    collector.add("https://example.com/cenik.pdf#page=2")

    assert collector.links[0].url == "https://example.com/cenik.pdf"


def test_skips_non_http_and_skipped_urls():
    collector = DocumentLinkCollector()
    collector.add("ftp://example.com/cenik.pdf")
    collector.add("https://example.com/login/cenik.pdf")

    assert collector.links == []


def test_broken_crawl_result_does_not_raise():
    collector = DocumentLinkCollector()
    collector.add_links_from(SimpleNamespace(url="https://example.com/", links={"internal": None}))

    assert collector.links == []


def test_skips_technical_files():
    collector = DocumentLinkCollector()
    collector.add("https://example.com/robots.txt")
    collector.add("https://example.com/.well-known/security.txt")
    collector.add("https://example.com/LLMS.TXT")
    collector.add("https://example.com/dokumenty/uredni-hodiny.txt")

    assert [link.url for link in collector.links] == ["https://example.com/dokumenty/uredni-hodiny.txt"]
