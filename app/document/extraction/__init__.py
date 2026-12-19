"""
Text extraction: one extractor function per document format.

Every extractor has the same signature, (Path, ExtractionLimits) -> ExtractedDocument, so it can be replaced
without touching anything else. Cleaning and the error classification happen once, here.
"""
from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

from app.document.extraction.legacy_word import extract_doc
from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.extraction.opendocument import extract_odt
from app.document.extraction.pdf import extract_pdf
from app.document.extraction.plain_text import extract_csv, extract_plain_text
from app.document.extraction.presentation import extract_pptx
from app.document.extraction.rtf import extract_rtf
from app.document.extraction.spreadsheet import extract_spreadsheet
from app.document.extraction.text import clean_text, shorten
from app.document.extraction.word import extract_docx
from app.document.formats import DocumentFormat
from app.exception.document_exceptions import ExtractionError

Extractor = Callable[[Path, ExtractionLimits], ExtractedDocument]

EXTRACTORS: dict[DocumentFormat, Extractor] = {
    DocumentFormat.PDF: extract_pdf,
    DocumentFormat.DOCX: extract_docx,
    DocumentFormat.DOC: extract_doc,
    DocumentFormat.ODT: extract_odt,
    DocumentFormat.XLSX: extract_spreadsheet,
    DocumentFormat.XLS: extract_spreadsheet,
    DocumentFormat.ODS: extract_spreadsheet,
    DocumentFormat.PPTX: extract_pptx,
    DocumentFormat.RTF: extract_rtf,
    DocumentFormat.TXT: extract_plain_text,
    DocumentFormat.MD: extract_plain_text,
    DocumentFormat.CSV: extract_csv,
}

# Something is wrong with the job, not with the document (missing program, timeout, out of memory)
_ENVIRONMENT_ERRORS = (OSError, subprocess.SubprocessError, MemoryError)


def extract_document(path: Path, document_format: DocumentFormat, limits: ExtractionLimits) -> ExtractedDocument:
    """CPU-bound; run it via asyncio.to_thread."""
    extracted = _run_extractor(EXTRACTORS[document_format], path, limits)
    markdown = clean_text(extracted.markdown)
    if not markdown:
        raise ExtractionError("document contains no text (scanned document?)", transient=False)

    shortened = shorten(markdown, limits.max_characters)
    return ExtractedDocument(
        markdown=shortened,
        title=extracted.title,
        truncated=extracted.truncated or shortened != markdown,
    )


def _run_extractor(extractor: Extractor, path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    try:
        return extractor(path, limits)
    except ExtractionError:
        raise
    except _ENVIRONMENT_ERRORS as e:
        raise ExtractionError(f"cannot run extraction: {e!r}", transient=True) from e
    except Exception as e:
        raise ExtractionError(f"cannot read document: {e!r}", transient=False) from e
