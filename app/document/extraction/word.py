"""
Text from DOCX: mammoth converts the document to semantic HTML (headings, lists, tables), then to markdown.
"""
from __future__ import annotations

from pathlib import Path

import mammoth
from markdownify import markdownify

from app.document.extraction.model import ExtractedDocument, ExtractionLimits

# Images would end up as huge base64 data URIs; leave them out
_WITHOUT_IMAGES = mammoth.images.img_element(lambda image: {})


def extract_docx(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    with path.open("rb") as file:
        html = mammoth.convert_to_html(file, convert_image=_WITHOUT_IMAGES).value
    return ExtractedDocument(markdown=html_to_markdown(html), title=None, truncated=False)


def html_to_markdown(html: str) -> str:
    # Word tables have no header cells: the first row becomes the header. No escaping: the text is for a chatbot.
    return markdownify(
        html,
        heading_style="ATX",
        strip=["img"],
        table_infer_header=True,
        escape_asterisks=False,
        escape_underscores=False,
    )
