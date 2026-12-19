"""
Text from PDF via PDFium, the PDF engine of Chrome (no OCR: scanned documents yield no text).

PDFium must never be called from two threads at once; it runs in its own child process per document
(see isolation.py), which also contains its crashes and memory blow-ups.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import pypdfium2 as pdfium

from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.extraction.text import clean_text

logger = logging.getLogger(__name__)

# PDFium joins words hyphenated at a line end and marks the join with U+FFFE (\x02 in some APIs)
_HYPHENATION_MARKS = re.compile("[\ufffe\x02]")
# Control characters (except tab and newline), soft hyphens and private-use symbols of fonts like Symbol/Wingdings
_NOT_TEXT = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\ue000-\uf8ff]")


def extract_pdf(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    # Read into memory (at most the download limit): a broken file then fails as a document error, not a file error
    with pdfium.PdfDocument(path.read_bytes()) as pdf:
        page_count = len(pdf)
        page_texts = [readable_text(_page_text(pdf, index)) for index in range(min(page_count, limits.max_pages))]
        title = clean_text(pdf.get_metadata_value("Title") or "") or None
    return ExtractedDocument(
        markdown="\n\n".join(text for text in page_texts if text),
        title=title,
        truncated=page_count > limits.max_pages,
    )


def readable_text(text: str) -> str:
    text = _HYPHENATION_MARKS.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _NOT_TEXT.sub("", text).strip()


def _page_text(pdf: pdfium.PdfDocument, index: int) -> str:
    """One broken page must not discard the whole document."""
    try:
        page = pdf[index]
        textpage = page.get_textpage()
        try:
            return textpage.get_text_range()
        finally:
            textpage.close()
            page.close()
    except Exception as e:
        logger.debug("Failed to extract text from PDF page %s: %r", index + 1, e)
        return ""
