"""
Text from DOCX: mammoth converts the document to semantic HTML (headings, lists, tables), then to markdown.
"""
from __future__ import annotations

from pathlib import Path

import mammoth

from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.extraction.text import html_to_markdown

# Images would end up as huge base64 data URIs; leave them out
_WITHOUT_IMAGES = mammoth.images.img_element(lambda image: {})


def extract_docx(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    with path.open("rb") as file:
        html = mammoth.convert_to_html(file, convert_image=_WITHOUT_IMAGES).value
    return ExtractedDocument(markdown=html_to_markdown(html), title=None, truncated=False)
