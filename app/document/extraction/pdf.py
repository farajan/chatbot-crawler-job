"""
Text from PDF (no OCR: scanned documents yield no text).
"""
from __future__ import annotations

import logging
from pathlib import Path

from pypdf import PageObject, PasswordType, PdfReader

from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.extraction.text import clean_text
from app.exception.document_exceptions import ExtractionError

logger = logging.getLogger(__name__)


def extract_pdf(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    reader = PdfReader(path)
    if reader.is_encrypted and reader.decrypt("") == PasswordType.NOT_DECRYPTED:
        raise ExtractionError("encrypted with a password", transient=False)

    pages = reader.pages[: limits.max_pages]
    page_texts = [clean_text(_page_text(page)) for page in pages]
    return ExtractedDocument(
        markdown="\n\n".join(text for text in page_texts if text),
        title=_title(reader),
        truncated=len(reader.pages) > limits.max_pages,
    )


def _page_text(page: PageObject) -> str:
    """One broken page must not discard the whole document."""
    try:
        return page.extract_text() or ""
    except Exception as e:
        logger.debug("Failed to extract text from a PDF page: %r", e)
        return ""


def _title(reader: PdfReader) -> str | None:
    title = clean_text(reader.metadata.title or "") if reader.metadata else ""
    return title or None
