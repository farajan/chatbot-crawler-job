"""
Text extraction: one extractor function per document format.

Every extractor has the same signature, (Path, ExtractionLimits) -> ExtractedDocument, so it can be replaced
without touching anything else. Cleaning and the error classification happen once, here.

Extractors are imported only when their format is extracted: the extraction runs in a short-lived child
process (see isolation.py), which then loads just the one library it needs.
"""
from __future__ import annotations

import importlib
from collections.abc import Callable
from pathlib import Path

from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.extraction.text import clean_text, shorten
from app.document.formats import DocumentFormat
from app.exception.document_exceptions import ExtractionError

Extractor = Callable[[Path, ExtractionLimits], ExtractedDocument]

# Format -> (module in this package, function)
EXTRACTORS: dict[DocumentFormat, tuple[str, str]] = {
    DocumentFormat.PDF: ("pdf", "extract_pdf"),
    DocumentFormat.DOCX: ("word", "extract_docx"),
    DocumentFormat.DOC: ("legacy_word", "extract_doc"),
    DocumentFormat.ODT: ("opendocument", "extract_odt"),
    DocumentFormat.XLSX: ("spreadsheet", "extract_spreadsheet"),
    DocumentFormat.XLS: ("spreadsheet", "extract_spreadsheet"),
    DocumentFormat.ODS: ("spreadsheet", "extract_spreadsheet"),
    DocumentFormat.PPTX: ("presentation", "extract_pptx"),
    DocumentFormat.RTF: ("rtf", "extract_rtf"),
    DocumentFormat.TXT: ("plain_text", "extract_plain_text"),
    DocumentFormat.MD: ("plain_text", "extract_plain_text"),
    DocumentFormat.CSV: ("plain_text", "extract_csv"),
}

# Something is wrong with the job, not with the document (missing program, out of memory)
_ENVIRONMENT_ERRORS = (OSError, MemoryError)


def extract_document(path: Path, document_format: DocumentFormat, limits: ExtractionLimits) -> ExtractedDocument:
    extracted = _run_extractor(load_extractor(document_format), path, limits)
    markdown = clean_text(extracted.markdown)
    if not markdown:
        raise ExtractionError("document contains no text (scanned document?)", transient=False)

    shortened = shorten(markdown, limits.max_characters)
    return ExtractedDocument(
        markdown=shortened,
        title=extracted.title,
        truncated=extracted.truncated or shortened != markdown,
    )


def load_extractor(document_format: DocumentFormat) -> Extractor:
    module_name, function_name = EXTRACTORS[document_format]
    module = importlib.import_module(f"{__name__}.{module_name}")
    return getattr(module, function_name)


def _run_extractor(extractor: Extractor, path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    try:
        return extractor(path, limits)
    except ExtractionError:
        raise
    except _ENVIRONMENT_ERRORS as e:
        raise ExtractionError(f"cannot run extraction: {e!r}", transient=True) from e
    except Exception as e:
        raise ExtractionError(f"cannot read document: {e!r}", transient=False) from e
