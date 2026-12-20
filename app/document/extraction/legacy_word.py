"""
Text from DOC (Word 97-2003) via the antiword program; no maintained Python library reads DOC.

antiword cannot read very short documents (under ~250 characters) and Word 6/95 files with Czech text;
those end as permanent errors. It leaves out headers, footers and comments.
"""
from __future__ import annotations

import re
import signal
import subprocess
from pathlib import Path

from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.exception.document_exceptions import ExtractionError

_PICTURE_PLACEHOLDER = "[pic]"
_SPACE_RUN = re.compile(r" {2,}")
_LINE_ONLY_OF_RULES = re.compile(r"^[ |-]+$", re.MULTILINE)  # footnote separators, empty table rows


def extract_doc(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    return ExtractedDocument(markdown=tidy_antiword_output(run_antiword(path)), title=None, truncated=False)


def run_antiword(path: Path) -> str:
    # -m UTF-8.txt: output encoding, -w 0: no line wrapping. A list of arguments, never a shell.
    # No timeout here: the whole extraction process is killed after DOCUMENT_TIMEOUT_SECONDS (isolation.py).
    try:
        completed = subprocess.run(
            ["antiword", "-m", "UTF-8.txt", "-w", "0", str(path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
        )
    except subprocess.CalledProcessError as e:
        raise _antiword_error(e) from e
    return completed.stdout.decode("utf-8", errors="replace")


def tidy_antiword_output(text: str) -> str:
    """antiword pads table cells with spaces to a fixed width; that is up to two thirds of the output."""
    text = text.replace(_PICTURE_PLACEHOLDER, "")
    text = _LINE_ONLY_OF_RULES.sub("", text)
    return _SPACE_RUN.sub(" ", text)


def _antiword_error(error: subprocess.CalledProcessError) -> ExtractionError:
    if error.returncode < 0:
        return ExtractionError(f"antiword crashed ({signal.Signals(-error.returncode).name})", transient=True)
    stderr = error.stderr.decode("utf-8", errors="replace").strip()
    if "mapping file" in stderr:
        return ExtractionError(f"antiword is not installed correctly: {stderr}", transient=True)
    return ExtractionError(f"antiword cannot read the document: {stderr}", transient=False)
