"""
Text from PPTX: one section per slide with the text of its shapes, its tables and the speaker notes.
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.shapes.base import BaseShape
from pptx.slide import Slide

from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.extraction.tables import normalize_rows, table_to_markdown


def extract_pptx(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    slides = list(Presentation(str(path)).slides)
    sections = [
        slide_to_markdown(number, slide, limits.max_table_rows)
        for number, slide in enumerate(slides[: limits.max_pages], start=1)
    ]
    return ExtractedDocument(
        markdown="\n\n".join(section for section in sections if section),
        title=None,
        truncated=len(slides) > limits.max_pages,
    )


def slide_to_markdown(number: int, slide: Slide, max_table_rows: int) -> str:
    parts = [shape_to_markdown(shape, max_table_rows) for shape in _all_shapes(slide.shapes)]
    parts.append(_notes(slide))
    content = "\n\n".join(part for part in parts if part)
    return f"## Snímek {number}\n\n{content}" if content else ""


def shape_to_markdown(shape: BaseShape, max_table_rows: int) -> str:
    if shape.has_text_frame:
        return shape.text_frame.text.strip()
    if shape.has_table:
        rows = ([cell.text for cell in row.cells] for row in shape.table.rows)
        return table_to_markdown(normalize_rows(rows, max_table_rows).rows)
    return ""


def _all_shapes(shapes) -> Iterator[BaseShape]:
    """Shapes of a slide, including the shapes inside groups."""
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _all_shapes(shape.shapes)
        else:
            yield shape


def _notes(slide: Slide) -> str:
    if not slide.has_notes_slide:
        return ""
    return slide.notes_slide.notes_text_frame.text.strip()
