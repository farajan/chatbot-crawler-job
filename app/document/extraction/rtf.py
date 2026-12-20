"""
Text from RTF. Non-ASCII characters are stored either as \\uN escapes or as bytes of the code page
declared in the header (\\ansicpg1250 on Czech Windows).
"""
from __future__ import annotations

import codecs
import re
from pathlib import Path

from striprtf.striprtf import rtf_to_text

from app.document.extraction.model import ExtractedDocument, ExtractionLimits

_CODE_PAGE = re.compile(rb"\\ansicpg(\d+)")
_DEFAULT_ENCODING = "cp1252"  # the RTF default when the header declares none
_HEADER_BYTES = 4096


def extract_rtf(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    data = path.read_bytes()
    encoding = rtf_encoding(data[:_HEADER_BYTES])
    text = rtf_to_text(data.decode(encoding, errors="replace"), encoding=encoding, errors="replace")
    return ExtractedDocument(markdown=text, title=None, truncated=False)


def rtf_encoding(header: bytes) -> str:
    match = _CODE_PAGE.search(header)
    if match is None:
        return _DEFAULT_ENCODING
    encoding = f"cp{int(match.group(1))}"
    return encoding if _is_known(encoding) else _DEFAULT_ENCODING


def _is_known(encoding: str) -> bool:
    try:
        codecs.lookup(encoding)
        return True
    except LookupError:
        return False
