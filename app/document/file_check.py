"""
Check what was actually downloaded before extracting text from it.

The link only promises a format (by its extension); the first bytes of the file decide.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

from app.document.downloader import DownloadedFile
from app.document.formats import FORMAT_SPECS, DocumentFormat, FileSignature
from app.exception.document_exceptions import FileCheckError

# PDF readers look for the header within the first 1024 bytes
HEAD_BYTES = 1024

_PDF_MAGIC = b"%PDF-"
_ZIP_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")
_RTF_MAGIC = b"{\\rtf"
_HTML_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml"})
_HTML_STARTS = (b"<!doctype html", b"<html")


def check_file(file: DownloadedFile, link_format: DocumentFormat, max_unpacked_bytes: int) -> DocumentFormat:
    """Returns the format to extract the file with."""
    head = read_head(file.path)
    signature = detect_signature(head)
    # Servers often send a wrong Content-Type; a binary signature cannot be an HTML page, so only text is judged by it
    if signature in (FileSignature.TEXT, None) and looks_like_html(file.content_type, head):
        raise FileCheckError("server returned an HTML page instead of a document")

    document_format = resolve_format(link_format, signature)
    if signature is FileSignature.ZIP:
        check_unpacked_size(file.path, max_unpacked_bytes)
    return document_format


def read_head(path: Path) -> bytes:
    with path.open("rb") as file:
        return file.read(HEAD_BYTES)


def looks_like_html(content_type: str, head: bytes) -> bool:
    """An error page, a login page or a deleted document replaced by a generic page."""
    return content_type in _HTML_CONTENT_TYPES or head.lstrip().lower().startswith(_HTML_STARTS)


def detect_signature(head: bytes) -> FileSignature | None:
    # The order matters: RTF is also text without NUL bytes, so TEXT goes last
    if _PDF_MAGIC in head:
        return FileSignature.PDF
    if head.startswith(_ZIP_MAGIC):
        return FileSignature.ZIP
    if head.startswith(_OLE_MAGIC):
        return FileSignature.OLE
    if head.startswith(_RTF_MAGIC):
        return FileSignature.RTF
    if head and b"\x00" not in head:
        return FileSignature.TEXT
    return None


def resolve_format(link_format: DocumentFormat, signature: FileSignature | None) -> DocumentFormat:
    """The link's format, unless the file unambiguously is something else."""
    if signature == FORMAT_SPECS[link_format].signature:
        return link_format
    # Only signatures that name one format can override the link; ".doc" files saved as RTF are common
    if signature is FileSignature.PDF:
        return DocumentFormat.PDF
    if signature is FileSignature.RTF:
        return DocumentFormat.RTF
    raise FileCheckError(f"link promises {link_format}, but the file is {signature or 'unknown'}")


def check_unpacked_size(path: Path, max_unpacked_bytes: int) -> None:
    """Zip bomb protection for ZIP based formats; the sizes are the ones declared in the archive."""
    try:
        with zipfile.ZipFile(path) as archive:
            unpacked_bytes = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as e:
        raise FileCheckError(f"broken ZIP archive: {e}") from e
    if unpacked_bytes > max_unpacked_bytes:
        raise FileCheckError(f"unpacks to {unpacked_bytes} bytes, more than {max_unpacked_bytes}")
