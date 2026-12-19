"""
Extraction in a child process gives the same result as in-process extraction, and keeps the error classification.
"""
import asyncio
import sys

import pytest

from app.document.child_process import ChildProcessFailed, run_child_process
from app.document.extraction import extract_document
from app.document.extraction.isolation import child_environment, extract_in_child_process
from app.document.formats import DocumentFormat
from app.exception.document_exceptions import ExtractionError


def extract_isolated(path, document_format, limits, timeout_seconds=30):
    return asyncio.run(extract_in_child_process(path, document_format, limits, timeout_seconds))


@pytest.mark.parametrize(
    ("file_name", "document_format"),
    [("sample.pdf", DocumentFormat.PDF), ("sample.docx", DocumentFormat.DOCX), ("sample.xlsx", DocumentFormat.XLSX)],
)
def test_same_result_as_in_process(fixtures_dir, limits, file_name, document_format):
    path = fixtures_dir / file_name

    assert extract_isolated(path, document_format, limits) == extract_document(path, document_format, limits)


def test_document_error_keeps_its_classification(tmp_path, limits):
    path = tmp_path / "empty.txt"
    path.write_text(" \n", encoding="utf-8")

    with pytest.raises(ExtractionError, match="no text") as error:
        extract_isolated(path, DocumentFormat.TXT, limits)
    assert error.value.transient is False


def test_timeout_is_transient_error(fixtures_dir, limits):
    with pytest.raises(ExtractionError, match="timed out") as error:
        extract_isolated(fixtures_dir / "sample.pdf", DocumentFormat.PDF, limits, timeout_seconds=0.001)
    assert error.value.transient is True


def test_child_gets_no_secrets(monkeypatch):
    monkeypatch.setenv("DB_PASSWORD", "secret")

    assert "DB_PASSWORD" not in child_environment()


@pytest.mark.skipif(sys.platform != "linux", reason="the memory limit is enforced only on Linux")
def test_memory_limit_stops_a_runaway_child():
    code = "from app.document.extraction.worker import limit_memory; limit_memory(256 * 1024 * 1024); bytearray(1024 ** 3)"

    with pytest.raises(ChildProcessFailed, match="MemoryError"):
        asyncio.run(run_child_process([sys.executable, "-c", code], b"", child_environment(), 30))
