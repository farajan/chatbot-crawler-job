from uuid import uuid4

from app.db.crawl_page_repository import CrawlPageKey
from app.document.storage_decision import KnownDocuments, StorageAction, decide_storage

STORED = CrawlPageKey(id=uuid4(), url="https://www.example.com/Cenik.pdf", hash_content="hash-a")


def test_same_url_same_content_marks_seen():
    decision = decide_storage(KnownDocuments([STORED]), "http://example.com/Cenik.pdf", "hash-a")

    assert decision.action is StorageAction.MARK_SEEN
    assert decision.crawl_page_id == STORED.id


def test_same_url_new_content_updates():
    decision = decide_storage(KnownDocuments([STORED]), "https://example.com/Cenik.pdf", "hash-b")

    assert decision.action is StorageAction.UPDATE
    assert decision.crawl_page_id == STORED.id


def test_same_content_under_another_url_marks_seen():
    decision = decide_storage(KnownDocuments([STORED]), "https://example.com/cenik-2026.pdf", "hash-a")

    assert decision.action is StorageAction.MARK_SEEN
    assert decision.crawl_page_id == STORED.id


def test_new_content_equal_to_another_document_marks_that_one_seen():
    # Two copies of one document whose text changed (here: a repaired PDF font); the other copy was stored first
    other_copy = CrawlPageKey(id=uuid4(), url="https://www.example.com/cenik-kopie.pdf", hash_content="hash-b")

    decision = decide_storage(KnownDocuments([STORED, other_copy]), "https://example.com/Cenik.pdf", "hash-b")

    assert decision.action is StorageAction.MARK_SEEN
    assert decision.crawl_page_id == other_copy.id


def test_of_two_stored_copies_the_first_one_is_kept():
    second_copy = CrawlPageKey(id=uuid4(), url="https://www.example.com/cenik-kopie.pdf", hash_content="hash-a")

    decision = decide_storage(KnownDocuments([STORED, second_copy]), "https://example.com/cenik-kopie.pdf", "hash-a")

    assert decision.action is StorageAction.MARK_SEEN
    assert decision.crawl_page_id == STORED.id


def test_new_document_is_created():
    decision = decide_storage(KnownDocuments([STORED]), "https://example.com/vyhlaska.pdf", "hash-c")

    assert decision.action is StorageAction.CREATE
    assert decision.crawl_page_id is None


def test_added_page_is_known():
    known = KnownDocuments([])
    known.add(STORED)

    assert known.find_by_url("https://example.com/cenik.pdf") == STORED
    assert known.find_by_hash("hash-a") == STORED
