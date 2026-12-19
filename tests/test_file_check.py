import zipfile

import pytest

from app.document.downloader import DownloadedFile
from app.document.file_check import check_file, detect_signature, looks_like_html, resolve_format
from app.document.formats import DocumentFormat, FileSignature
from app.exception.document_exceptions import FileCheckError


@pytest.mark.parametrize(
    ("head", "signature"),
    [
        (b"%PDF-1.7\n", FileSignature.PDF),
        (b"\r\n%PDF-1.4", FileSignature.PDF),
        (b"PK\x03\x04rest", FileSignature.ZIP),
        (bytes.fromhex("D0CF11E0A1B11AE1") + b"rest", FileSignature.OLE),
        (b"{\\rtf1\\ansi", FileSignature.RTF),
        ("Poplatek za psa".encode(), FileSignature.TEXT),
        (b"\x00\x01binary", None),
        (b"", None),
    ],
)
def test_detect_signature(head, signature):
    assert detect_signature(head) == signature


def test_looks_like_html():
    assert looks_like_html("text/html", b"%PDF-")
    assert looks_like_html("", b"  <!DOCTYPE html><html>")
    assert looks_like_html("application/octet-stream", b"<html><body>Not found")
    assert not looks_like_html("application/pdf", b"%PDF-1.7")


def test_resolve_format_keeps_link_format_when_signature_matches():
    assert resolve_format(DocumentFormat.PDF, FileSignature.PDF) is DocumentFormat.PDF


def test_resolve_format_trusts_unambiguous_signature():
    assert resolve_format(DocumentFormat.PDF, FileSignature.RTF) is DocumentFormat.RTF
    assert resolve_format(DocumentFormat.RTF, FileSignature.PDF) is DocumentFormat.PDF


def test_resolve_format_rejects_mismatch():
    with pytest.raises(FileCheckError):
        resolve_format(DocumentFormat.PDF, FileSignature.ZIP)
    with pytest.raises(FileCheckError):
        resolve_format(DocumentFormat.PDF, None)


def test_check_file_rejects_html_page(tmp_path):
    path = tmp_path / "cenik.pdf"
    path.write_bytes(b"<!DOCTYPE html><html><body>Stranka nenalezena</body></html>")

    with pytest.raises(FileCheckError) as error:
        check_file(DownloadedFile(path, path.stat().st_size, "text/html"), DocumentFormat.PDF, 1024)
    assert error.value.transient is False


def test_check_file_returns_format(tmp_path):
    path = tmp_path / "cenik.pdf"
    path.write_bytes(b"%PDF-1.7\n...")

    document_format = check_file(DownloadedFile(path, 12, "application/pdf"), DocumentFormat.PDF, 1024)

    assert document_format is DocumentFormat.PDF


def test_check_unpacked_size_rejects_zip_bomb(tmp_path):
    from app.document.file_check import check_unpacked_size

    path = tmp_path / "bomb.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("content.xml", b"\x00" * 10_000_000)

    with pytest.raises(FileCheckError):
        check_unpacked_size(path, max_unpacked_bytes=1_000_000)
