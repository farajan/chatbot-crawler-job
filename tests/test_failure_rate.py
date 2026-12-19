from collections import Counter

from app.service.document_crawler_service import Outcome, has_high_failure_rate


def test_most_documents_failed_temporarily():
    assert has_high_failure_rate(Counter({Outcome.FAILED_TRANSIENT: 6, Outcome.CREATED: 4}))


def test_half_is_not_most():
    assert not has_high_failure_rate(Counter({Outcome.FAILED_TRANSIENT: 5, Outcome.CREATED: 5}))


def test_dead_links_do_not_count():
    assert not has_high_failure_rate(Counter({Outcome.FAILED_PERMANENT: 10, Outcome.CREATED: 1}))


def test_skipped_documents_do_not_count():
    assert has_high_failure_rate(Counter({Outcome.FAILED_TRANSIENT: 3, Outcome.SEEN: 1, Outcome.SKIPPED_LIMIT: 100}))


def test_nothing_processed():
    assert not has_high_failure_rate(Counter({Outcome.SKIPPED_LIMIT: 5}))
    assert not has_high_failure_rate(Counter())
