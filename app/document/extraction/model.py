"""
What goes into and comes out of text extraction.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExtractionLimits:
    max_pages: int  # PDF pages, PPTX slides
    max_table_rows: int  # rows read from all tables of one document
    max_characters: int  # text of one document
    command_timeout_seconds: float  # external programs (catdoc)


@dataclass(frozen=True)
class ExtractedDocument:
    """Text of a document. Extractors return it raw; extract_document returns it cleaned and shortened."""

    markdown: str
    title: str | None
    truncated: bool  # something was left out because of the limits (only logged)
