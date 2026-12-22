"""
Leave out the document links that a client's rules do not want (app/client/rules.py).

A document is judged by its URL, the texts of its links and the pages that link it:
1. include matches: downloaded, whatever the other rules say
2. exclude matches: skipped
3. otherwise one page that allows it is enough; a page does not allow it when the page is excluded, or when the
   page keeps only recent documents and this one is old

A document left out is not marked as seen, so a version stored by an earlier crawl goes stale.
"""
from __future__ import annotations

import fnmatch
import re
from collections import Counter
from datetime import date
from enum import StrEnum
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, unquote, urlparse

from app.client.rules import DocumentRules, RecentPagesRule
from app.document.links import DocumentLink

_YEAR = re.compile(r"(?<!\d)(20\d{2})(?!\d)")


class SkipReason(StrEnum):
    EXCLUDED_DOCUMENT = "excluded_document"
    EXCLUDED_PAGE = "excluded_page"
    OLD = "old"


def filter_links(
    links: list[DocumentLink],
    rules: DocumentRules,
    today: date,
) -> tuple[list[DocumentLink], Counter[SkipReason]]:
    """The links to download, in their order, and how many were skipped for which reason."""
    kept: list[DocumentLink] = []
    skipped: Counter[SkipReason] = Counter()
    for link in links:
        reason = _skip_reason(link, rules, today)
        if reason is None:
            kept.append(link)
        else:
            skipped[reason] += 1
    return kept, skipped


def _skip_reason(link: DocumentLink, rules: DocumentRules, today: date) -> SkipReason | None:
    document = [_comparable(link.url), *(text.lower() for text in link.link_texts)]
    if _matches_any(document, rules.include):
        return None
    if _matches_any(document, rules.exclude):
        return SkipReason.EXCLUDED_DOCUMENT

    page_reasons = [_page_skip_reason(page, link, rules, today) for page in link.source_pages]
    if not page_reasons or None in page_reasons:
        return None
    return page_reasons[0]


def _page_skip_reason(page: str, link: DocumentLink, rules: DocumentRules, today: date) -> SkipReason | None:
    page = _comparable(page)
    if _matches_any([page], rules.exclude_pages):
        return SkipReason.EXCLUDED_PAGE
    for rule in rules.recent_pages:
        if _matches_any([page], rule.pages) and not _is_recent(link, rule, today):
            return SkipReason.OLD
    return None


def _is_recent(link: DocumentLink, rule: RecentPagesRule, today: date) -> bool:
    years = [int(year) for text in _texts_with_years(link) for year in _YEAR.findall(text)]
    if not years:
        return rule.keep_undated
    return max(years) > today.year - rule.years


def _texts_with_years(link: DocumentLink) -> list[str]:
    """File name, query values (download.php?original=zapis_2026.pdf) and link texts; not numeric ids (file=2031)."""
    parsed = urlparse(link.url)
    query_values = [value for _, value in parse_qsl(parsed.query) if not value.isdigit()]
    return [PurePosixPath(unquote(parsed.path)).name, *query_values, *link.link_texts]


def _comparable(url: str) -> str:
    """Host without www, path and query: lowercased and decoded, like the patterns."""
    parsed = urlparse(url)
    comparable = (parsed.hostname or "").removeprefix("www.") + unquote(parsed.path).rstrip("/")
    if parsed.query:
        comparable += "?" + unquote(parsed.query)
    return comparable.lower()


def _matches_any(targets: list[str], patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(target, pattern) for target in targets for pattern in patterns)
