"""
Text from PDF via PDFium, the PDF engine of Chrome (no OCR: scanned documents yield no text).

A font embedded without a map to Unicode yields garbage. Some of them can be repaired (see pdf_fonts.py);
a document that stays unreadable fails, so the garbage never reaches the chatbot.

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
from app.exception.document_exceptions import ExtractionError

logger = logging.getLogger(__name__)

# PDFium joins words hyphenated at a line end and marks the join with U+FFFE (\x02 in some APIs)
_HYPHENATION_MARKS = re.compile("[\ufffe\x02]")
# Control characters (except tab and newline), soft hyphens and private-use symbols of fonts like Symbol/Wingdings
_NOT_TEXT = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\ue000-\uf8ff]")
# U+FFFD: a character the PDF itself maps to "unknown"; a run of them (with spaces between) goes whole
_UNKNOWN_CHARACTERS = re.compile("\ufffd(?:[ \ufffd]*\ufffd)?")
# Readable text is mostly letters and digits (at least 87 % in real documents); garbage from a font without
# a character map is mostly punctuation (at most 43 %)
_MIN_LETTERS_AND_DIGITS = 0.5


def extract_pdf(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    document = _extract(path, limits)
    if document.markdown and is_readable(document.markdown):
        return document

    # No text or garbage: the fonts may lack a character map. Their raw codes below 32 are dropped as control
    # characters, so such a document can come out empty, like a scanned one.
    # Imported only here: pikepdf takes a tenth of a second to load, and few documents need it.
    from app.document.extraction.pdf_fonts import with_character_maps

    repaired = with_character_maps(path)
    if repaired is not None:
        document = _extract(repaired, limits)
    if not is_readable(document.markdown):
        raise ExtractionError("document text is not readable (font without a character map?)", transient=False)
    return document


def readable_text(text: str) -> str:
    text = _HYPHENATION_MARKS.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _UNKNOWN_CHARACTERS.sub("", text)
    return _NOT_TEXT.sub("", text).strip()


def is_readable(text: str) -> bool:
    """True also for no text at all: that is reported as a scanned document."""
    visible = [character for character in text if not character.isspace()]
    return sum(character.isalnum() for character in visible) >= _MIN_LETTERS_AND_DIGITS * len(visible)


def _extract(source: Path | bytes, limits: ExtractionLimits) -> ExtractedDocument:
    with pdfium.PdfDocument(source) as pdf:
        page_count = len(pdf)
        page_texts = [readable_text(_page_text(pdf, index)) for index in range(min(page_count, limits.max_pages))]
        title = clean_text(pdf.get_metadata_value("Title") or "") or None
    return ExtractedDocument(
        markdown="\n\n".join(text for text in page_texts if text),
        title=title,
        truncated=page_count > limits.max_pages,
    )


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
