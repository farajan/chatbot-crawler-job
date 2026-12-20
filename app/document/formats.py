"""
Supported document formats: how to recognize them by the URL and by the first bytes of the file.

FORMAT_SPECS is the single source of truth. Link collection, the file check and the asset blocklist
of the page crawl are all derived from it.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, urlparse


class DocumentFormat(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    DOC = "doc"
    ODT = "odt"
    XLSX = "xlsx"
    XLS = "xls"
    ODS = "ods"
    PPTX = "pptx"
    RTF = "rtf"
    TXT = "txt"
    MD = "md"
    CSV = "csv"


class FileSignature(StrEnum):
    """What the first bytes of a file look like."""

    PDF = "pdf"  # %PDF- within the first 1024 bytes
    ZIP = "zip"  # PK\x03\x04: DOCX, XLSX, PPTX, ODT, ODS
    OLE = "ole"  # D0 CF 11 E0 A1 B1 1A E1: DOC, XLS
    RTF = "rtf"  # {\rtf
    TEXT = "text"  # no NUL bytes: TXT, MD, CSV


@dataclass(frozen=True)
class FormatSpec:
    extensions: tuple[str, ...]
    signature: FileSignature


FORMAT_SPECS: dict[DocumentFormat, FormatSpec] = {
    DocumentFormat.PDF: FormatSpec((".pdf",), FileSignature.PDF),
    DocumentFormat.DOCX: FormatSpec((".docx",), FileSignature.ZIP),
    DocumentFormat.DOC: FormatSpec((".doc",), FileSignature.OLE),
    DocumentFormat.ODT: FormatSpec((".odt",), FileSignature.ZIP),
    DocumentFormat.XLSX: FormatSpec((".xlsx",), FileSignature.ZIP),
    DocumentFormat.XLS: FormatSpec((".xls",), FileSignature.OLE),
    DocumentFormat.ODS: FormatSpec((".ods",), FileSignature.ZIP),
    DocumentFormat.PPTX: FormatSpec((".pptx",), FileSignature.ZIP),
    DocumentFormat.RTF: FormatSpec((".rtf",), FileSignature.RTF),
    DocumentFormat.TXT: FormatSpec((".txt",), FileSignature.TEXT),
    DocumentFormat.MD: FormatSpec((".md", ".markdown"), FileSignature.TEXT),
    DocumentFormat.CSV: FormatSpec((".csv",), FileSignature.TEXT),
}

_FORMAT_BY_EXTENSION: dict[str, DocumentFormat] = {
    extension: document_format
    for document_format, spec in FORMAT_SPECS.items()
    for extension in spec.extensions
}

# With the leading dot, e.g. ".pdf"
DOCUMENT_EXTENSIONS: tuple[str, ...] = tuple(_FORMAT_BY_EXTENSION)


def format_from_url(url: str) -> DocumentFormat | None:
    """Format by the extension of the URL path, or of a query value (download.php?file=cenik.pdf)."""
    parsed = urlparse(url)
    query_values = [value for _, value in parse_qsl(parsed.query)]
    for file_name in [parsed.path, *query_values]:
        document_format = _format_from_file_name(file_name)
        if document_format is not None:
            return document_format
    return None


def _format_from_file_name(file_name: str) -> DocumentFormat | None:
    suffix = PurePosixPath(file_name.split("?")[0].lower()).suffix
    return _FORMAT_BY_EXTENSION.get(suffix)
