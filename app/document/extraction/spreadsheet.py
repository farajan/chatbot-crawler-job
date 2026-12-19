"""
Text from spreadsheets: XLSX, XLS and ODS, all read by python-calamine, one markdown table per sheet.

max_table_rows is a limit for the whole workbook, not per sheet: a workbook with 100 sheets would otherwise
read 100 times more.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from python_calamine import CalamineWorkbook

from app.document.extraction.model import ExtractedDocument, ExtractionLimits
from app.document.extraction.tables import TableRows, normalize_rows, table_to_markdown


@dataclass(frozen=True)
class Sheet:
    name: str
    rows: TableRows


def extract_spreadsheet(path: Path, limits: ExtractionLimits) -> ExtractedDocument:
    return sheets_to_document(read_sheets(path, limits.max_table_rows))


def read_sheets(path: Path, max_rows: int) -> list[Sheet]:
    """Reads sheet after sheet until max_rows rows are read in total."""
    workbook = CalamineWorkbook.from_path(path)
    sheets: list[Sheet] = []
    rows_left = max_rows
    for name in workbook.sheet_names:
        rows = workbook.get_sheet_by_name(name).iter_rows()
        sheet = Sheet(name=name, rows=normalize_rows(rows, rows_left))
        sheets.append(sheet)
        rows_left -= sheet.rows.rows_read
        if rows_left <= 0:
            break
    return sheets


def sheets_to_document(sheets: list[Sheet]) -> ExtractedDocument:
    sections = [f"## {sheet.name}\n\n{table_to_markdown(sheet.rows.rows)}" for sheet in sheets if sheet.rows.rows]
    return ExtractedDocument(
        markdown="\n\n".join(sections),
        title=None,
        truncated=any(sheet.rows.truncated for sheet in sheets),
    )
