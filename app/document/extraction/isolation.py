"""
Extract a document in a short-lived child process.

The child is killed after the timeout together with any program it started, and it has its own memory limit,
so a document that hangs, crashes a native library or eats memory fails alone and the crawl goes on.
Any death of the child without an answer is a transient error: the stored version of the document is kept.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from app.document.child_process import ChildProcessFailed, run_child_process
from app.document.extraction import worker
from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.formats import DocumentFormat
from app.exception.document_exceptions import ExtractionError

_PROJECT_ROOT = Path(__file__).resolve().parents[3]


async def extract_in_child_process(
    path: Path,
    document_format: DocumentFormat,
    limits: ExtractionLimits,
    timeout_seconds: float,
) -> ExtractedDocument:
    command = [sys.executable, "-X", "faulthandler", "-m", worker.__name__]
    request = worker.encode_request(path, document_format, limits)
    try:
        response = await run_child_process(command, request, child_environment(), timeout_seconds)
    except ChildProcessFailed as e:
        raise ExtractionError(f"extraction process failed: {e}", transient=True) from e
    return worker.decode_response(response)


def child_environment() -> dict[str, str]:
    """Only what Python and antiword need; no database credentials or other secrets."""
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": "/tmp",
        "LC_ALL": "C.UTF-8",
        "PYTHONPATH": str(_PROJECT_ROOT),
    }
