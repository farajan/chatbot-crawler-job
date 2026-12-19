import datetime
import itertools

from app.document.extraction.tables import MAX_TABLE_COLUMNS, format_cell, normalize_rows, table_to_markdown


def test_format_cell():
    assert format_cell(None) == ""
    assert format_cell(500.0) == "500"
    assert format_cell(12.5) == "12.5"
    assert format_cell(datetime.date(2026, 1, 1)) == "2026-01-01"
    assert format_cell(datetime.datetime(2026, 1, 1, 8, 30)) == "2026-01-01T08:30:00"
    assert format_cell("  Svoz odpadu ") == "Svoz odpadu"


def test_normalize_rows_drops_empty_rows_and_trailing_columns():
    rows = [["Služba", "Cena", None], [None, None, None], ["Svoz odpadu", 900.0, ""]]

    table = normalize_rows(rows, max_rows=100)

    assert table.rows == [["Služba", "Cena"], ["Svoz odpadu", "900"]]
    assert not table.truncated


def test_normalize_rows_counts_read_rows_not_kept_rows():
    endless_empty_rows = itertools.repeat([None, None])

    table = normalize_rows(endless_empty_rows, max_rows=1000)

    assert table.rows == []
    assert table.truncated


def test_normalize_rows_limits_columns():
    table = normalize_rows([list(range(MAX_TABLE_COLUMNS + 50))], max_rows=10)

    assert len(table.rows[0]) == MAX_TABLE_COLUMNS


def test_table_to_markdown():
    markdown = table_to_markdown([["Služba", "Cena"], ["Svoz | odpad", "900"], ["Víceřádkový\ntext"]])

    assert markdown == (
        "| Služba | Cena |\n"
        "| --- | --- |\n"
        "| Svoz \\| odpad | 900 |\n"
        "| Víceřádkový text |  |"
    )


def test_table_to_markdown_empty():
    assert table_to_markdown([]) == ""


def test_normalize_rows_reports_rows_read_including_empty():
    table = normalize_rows([["a"], [None], ["b"]], max_rows=10)

    assert table.rows == [["a"], ["b"]]
    assert table.rows_read == 3
