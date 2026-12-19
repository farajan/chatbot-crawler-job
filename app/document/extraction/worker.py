"""
Child process that extracts the text of one document: python -m app.document.extraction.worker

Protocol: the request comes as JSON on stdin, exactly one JSON response goes to stdout, either
{"markdown", "title", "truncated"} or {"error", "transient"}. Only the extractor of the requested format is imported.
"""
from __future__ import annotations

import dataclasses
import json
import os
import resource
import sys
from pathlib import Path
from typing import TextIO

from app.document.extraction import extract_document
from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.formats import DocumentFormat
from app.exception.document_exceptions import ExtractionError

# One document must not take the memory of the whole pod: on Kubernetes an out-of-memory child kills the container.
# Normal documents need tens of MB.
MEMORY_LIMIT_BYTES = 2 * 1024 * 1024 * 1024


def encode_request(path: Path, document_format: DocumentFormat, limits: ExtractionLimits) -> bytes:
    request = {"path": str(path), "format": document_format.value, "limits": dataclasses.asdict(limits)}
    return json.dumps(request).encode("utf-8")


def decode_response(data: bytes) -> ExtractedDocument:
    """The document, or the extraction error the child reported."""
    try:
        response = json.loads(data)
    except ValueError as e:
        raise ExtractionError(f"extraction process gave no valid answer: {e}", transient=True) from e
    if "error" in response:
        raise ExtractionError(response["error"], transient=response["transient"])
    return ExtractedDocument(markdown=response["markdown"], title=response["title"], truncated=response["truncated"])


def main() -> None:
    limit_memory(MEMORY_LIMIT_BYTES)
    result_stream = reserve_stdout_for_result()
    response = extract(json.loads(sys.stdin.buffer.read()))
    json.dump(response, result_stream)
    result_stream.flush()


def limit_memory(max_bytes: int) -> None:
    # RLIMIT_DATA counts memory actually used, not address space merely reserved by libraries.
    # Only Linux (the pod) enforces it; macOS refuses to set it.
    if sys.platform != "linux":
        return
    _, hard_limit = resource.getrlimit(resource.RLIMIT_DATA)
    limit = max_bytes if hard_limit == resource.RLIM_INFINITY else min(max_bytes, hard_limit)
    resource.setrlimit(resource.RLIMIT_DATA, (limit, hard_limit))


def reserve_stdout_for_result() -> TextIO:
    """Anything else written to stdout (a stray print, a native library) goes to stderr and cannot break the answer."""
    result_stream = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    return result_stream


def extract(request: dict) -> dict:
    try:
        document = extract_document(
            Path(request["path"]), DocumentFormat(request["format"]), ExtractionLimits(**request["limits"])
        )
    except ExtractionError as e:
        return {"error": str(e), "transient": e.transient}
    return {"markdown": document.markdown, "title": document.title, "truncated": document.truncated}


if __name__ == "__main__":
    main()
