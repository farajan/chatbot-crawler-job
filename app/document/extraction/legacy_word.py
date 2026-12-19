"""
Text from DOC (Word 97-2003) via the catdoc program; no maintained Python library reads DOC.

A missing program or a timeout is a problem of the environment (transient, see extract_document);
catdoc failing on the file is a problem of the document (permanent).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.exception.document_exceptions import ExtractionError


def extract_doc(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    return ExtractedDocument(markdown=run_catdoc(path, limits.command_timeout_seconds), title=None, truncated=False)


def run_catdoc(path: Path, timeout_seconds: float) -> str:
    # -d utf-8: output encoding, -w: no line wrapping. A list of arguments, never a shell.
    try:
        completed = subprocess.run(
            ["catdoc", "-d", "utf-8", "-w", str(path)],
            capture_output=True,
            timeout=timeout_seconds,
            check=True,
        )
    except subprocess.CalledProcessError as e:
        stderr = e.stderr.decode("utf-8", errors="replace").strip()
        raise ExtractionError(f"catdoc cannot read the document: {stderr}", transient=False) from e
    return completed.stdout.decode("utf-8", errors="replace")
