"""
What goes into and comes out of text extraction.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExtractionLimits:
    max_pages: int  # PDF pages, PPTX slides
    max_table_rows: int  # table rows: all sheets of a workbook together, each table of a presentation separately
    max_characters: int  # text of one document


@dataclass(frozen=True)
class ExtractedDocument:
    """Text of a document. Extractors return it raw; extract_document returns it cleaned and shortened."""

    markdown: str
    title: str | None
    truncated: bool  # something was left out because of the limits (only logged)
