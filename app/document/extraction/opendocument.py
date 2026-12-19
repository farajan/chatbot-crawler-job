"""
Text from ODT (OpenDocument text, LibreOffice).
"""
from __future__ import annotations

from pathlib import Path

from odfdo import Document

from app.document.extraction.model import ExtractedDocument, ExtractionLimits


def extract_odt(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    return ExtractedDocument(markdown=Document(path).to_markdown(), title=None, truncated=False)
