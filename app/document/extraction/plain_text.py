"""
Text from plain text files: TXT, MD (already markdown) and CSV (to a markdown table).
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.extraction.tables import normalize_rows, table_to_markdown
from app.document.extraction.text import decode_text

_CSV_DELIMITERS = ",;\t"
_CSV_FALLBACK_DELIMITER = ";"  # Czech Excel exports
_CSV_SNIFF_CHARACTERS = 10_000


def extract_plain_text(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    return ExtractedDocument(markdown=decode_text(path.read_bytes()), title=None, truncated=False)


def extract_csv(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    text = decode_text(path.read_bytes())
    # StringIO, not splitlines: a quoted cell may span several lines
    rows = csv.reader(io.StringIO(text, newline=""), delimiter=detect_delimiter(text))
    table = normalize_rows(rows, limits.max_table_rows)
    return ExtractedDocument(markdown=table_to_markdown(table.rows), title=None, truncated=table.truncated)


def detect_delimiter(text: str) -> str:
    try:
        return csv.Sniffer().sniff(text[:_CSV_SNIFF_CHARACTERS], delimiters=_CSV_DELIMITERS).delimiter
    except csv.Error:
        return _CSV_FALLBACK_DELIMITER
