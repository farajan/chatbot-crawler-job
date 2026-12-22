"""
What a client file in clients/ may contain (see clients/README.md).

A typo in a rule name is an error, not a silently ignored rule.
"""
from __future__ import annotations

import re
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def normalize_pattern(pattern: str) -> str:
    """Patterns are matched lowercased and without the scheme and www, see app/document/link_filter.py."""
    pattern = re.sub(r"^https?://", "", pattern.strip().lower())
    return pattern.removeprefix("www.")


Pattern = Annotated[str, AfterValidator(normalize_pattern)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RecentPagesRule(_Strict):
    # On these pages only documents with a year from the last `years` years in their file name or link text
    pages: list[Pattern]
    years: int = Field(ge=1)
    # Archives of minutes: a document without a year is old. Price lists, rules: it is the current one.
    keep_undated: bool = False


class DocumentRules(_Strict):
    max_documents: int | None = Field(default=None, ge=1)  # instead of MAX_DOCUMENTS
    exclude_pages: list[Pattern] = []  # documents linked only from these pages are skipped
    recent_pages: list[RecentPagesRule] = []
    exclude: list[Pattern] = []  # documents whose URL or link text matches are skipped
    include: list[Pattern] = []  # documents whose URL or link text matches are downloaded; wins over every rule


class ClientRules(_Strict):
    user_ids: list[UUID] = Field(min_length=1)  # a client has a different user on staging and on production
    documents: DocumentRules = DocumentRules()
