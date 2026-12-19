"""
Extract plain text from a PDF file (no OCR, scanned documents yield no text).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from pypdf import PasswordType, PdfReader

logger = logging.getLogger(__name__)


class PdfExtractionError(Exception):
    pass


@dataclass(frozen=True)
class ExtractedPdf:
    text: str
    title: str | None
    total_pages: int
    extracted_pages: int


def extract_pdf(path: Path, max_pages: int) -> ExtractedPdf:
    """CPU-bound; run it via asyncio.to_thread."""
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and reader.decrypt("") == PasswordType.NOT_DECRYPTED:
            raise PdfExtractionError("encrypted with a password")

        total_pages = len(reader.pages)
        extracted_pages = min(total_pages, max_pages)
        texts: list[str] = []
        for index in range(extracted_pages):
            try:
                page_text = reader.pages[index].extract_text() or ""
            except Exception as e:  # one broken page should not discard the whole document
                logger.debug("Failed to extract text from page %s of %s: %r", index, path, e)
                continue
            page_text = _clean(page_text)
            if page_text:
                texts.append(page_text)

        title = _clean(reader.metadata.title or "") if reader.metadata else ""
    except PdfExtractionError:
        raise
    except Exception as e:
        raise PdfExtractionError(f"cannot read PDF: {e!r}") from e

    return ExtractedPdf(
        text="\n\n".join(texts),
        title=title or None,
        total_pages=total_pages,
        extracted_pages=extracted_pages,
    )


def _clean(text: str) -> str:
    # PostgreSQL TEXT cannot store NUL characters; pypdf may also return lone surrogates that are not valid UTF-8
    return text.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8").strip()
