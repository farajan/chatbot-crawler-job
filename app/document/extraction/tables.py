"""
Tables to markdown, shared by CSV, spreadsheets and presentations.

Limits apply while reading: rows come from an iterator and only max_rows of them are ever read,
so a sheet with a million empty rows costs no more than a small one.
"""
from __future__ import annotations

import datetime
import itertools
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

# Wider tables are exports nobody reads; it is a code constant, not a setting
MAX_TABLE_COLUMNS = 100


@dataclass(frozen=True)
class TableRows:
    rows: list[list[str]]
    rows_read: int  # including the empty rows that were dropped
    truncated: bool  # more rows than max_rows


def normalize_rows(rows: Iterable[Sequence[object]], max_rows: int) -> TableRows:
    """Reads at most max_rows rows, formats the cells and drops empty rows and empty trailing columns."""
    read_rows = list(itertools.islice(rows, max_rows + 1))
    truncated = len(read_rows) > max_rows
    read_rows = read_rows[:max_rows]
    formatted = [[format_cell(value) for value in row[:MAX_TABLE_COLUMNS]] for row in read_rows]
    non_empty = [row for row in formatted if any(row)]
    return TableRows(rows=_drop_empty_trailing_columns(non_empty), rows_read=len(read_rows), truncated=truncated)


def format_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # spreadsheets store 500 as 500.0
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    return str(value).strip()


def table_to_markdown(rows: list[list[str]]) -> str:
    """The first row is the header. Rows of different length are padded."""
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    lines = [_markdown_row(rows[0], width), _markdown_row(["---"] * width, width)]
    lines += [_markdown_row(row, width) for row in rows[1:]]
    return "\n".join(lines)


def _markdown_row(cells: list[str], width: int) -> str:
    padded = cells + [""] * (width - len(cells))
    return "| " + " | ".join(_escape(cell) for cell in padded) + " |"


def _escape(cell: str) -> str:
    return cell.replace("|", "\\|").replace("\r\n", " ").replace("\n", " ")


def _drop_empty_trailing_columns(rows: list[list[str]]) -> list[list[str]]:
    width = max((_last_filled_index(row) + 1 for row in rows), default=0)
    return [row[:width] for row in rows]


def _last_filled_index(row: list[str]) -> int:
    return max((index for index, cell in enumerate(row) if cell), default=-1)
