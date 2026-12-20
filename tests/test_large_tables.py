"""
Spreadsheets that declare far more cells than they contain must not hang the job or exhaust memory.

The files are built here as minimal XML archives, so the test shows exactly what is inside.
"""
import time
import zipfile

import pytest

from app.document.extraction import extract_document
from app.document.extraction.model import ExtractionLimits
from app.document.formats import DocumentFormat
from app.exception.document_exceptions import ExtractionError

ODS_MIMETYPE = "application/vnd.oasis.opendocument.spreadsheet"


def write_ods(path, table_xml: str) -> None:
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2">'
        f"<office:body><office:spreadsheet>{table_xml}</office:spreadsheet></office:body>"
        "</office:document-content>"
    )
    manifest = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
        f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{ODS_MIMETYPE}"/>'
        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
        "</manifest:manifest>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", ODS_MIMETYPE, compress_type=zipfile.ZIP_STORED)
        archive.writestr("content.xml", content, compress_type=zipfile.ZIP_DEFLATED)
        archive.writestr("META-INF/manifest.xml", manifest, compress_type=zipfile.ZIP_DEFLATED)


def write_xlsx(path, sheets: dict[str, str]) -> None:
    """sheets: name -> <sheetData> content"""
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relationships = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package_relationships = "http://schemas.openxmlformats.org/package/2006/relationships"
    worksheet_type = f"{relationships}/worksheet"
    names = list(sheets)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            + "".join(
                f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                for i in range(1, len(names) + 1)
            )
            + "</Types>",
        )
        archive.writestr(
            "_rels/.rels",
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{package_relationships}">'
            f'<Relationship Id="rId1" Type="{relationships}/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        archive.writestr(
            "xl/workbook.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{main}" xmlns:r="{relationships}"><sheets>'
            + "".join(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(names, 1))
            + "</sheets></workbook>",
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{package_relationships}">'
            + "".join(
                f'<Relationship Id="rId{i}" Type="{worksheet_type}" Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, len(names) + 1)
            )
            + "</Relationships>",
        )
        for i, name in enumerate(names, 1):
            archive.writestr(
                f"xl/worksheets/sheet{i}.xml",
                f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{main}">'
                f"<sheetData>{sheets[name]}</sheetData></worksheet>",
            )


def text_cell(reference: str, text: str) -> str:
    return f'<c r="{reference}" t="inlineStr"><is><t>{text}</t></is></c>'


def test_inflated_ods_is_read_quickly(tmp_path, limits):
    # 8 kB file declaring 1024 columns x 1 048 572 rows of empty cells
    path = tmp_path / "inflated.ods"
    write_ods(
        path,
        '<table:table table:name="List1">'
        '<table:table-column table:number-columns-repeated="1024"/>'
        '<table:table-row><table:table-cell office:value-type="string"><text:p>Poplatek za psa</text:p>'
        "</table:table-cell></table:table-row>"
        '<table:table-row table:number-rows-repeated="1048572">'
        '<table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
        "</table:table>",
    )

    started = time.monotonic()
    document = extract_document(path, DocumentFormat.ODS, limits)

    assert time.monotonic() - started < 5
    assert document.markdown == "## List1\n\n| Poplatek za psa |\n| --- |"


def test_xlsx_spanning_whole_sheet_is_rejected_quickly(tmp_path, limits):
    # Two cells in opposite corners make a 16 384 x 1 048 576 range
    path = tmp_path / "corners.xlsx"
    write_xlsx(path, {"List1": f'<row r="1">{text_cell("XFD1", "x")}</row><row r="1048576">{text_cell("A1048576", "y")}</row>'})

    started = time.monotonic()
    with pytest.raises(ExtractionError) as error:
        extract_document(path, DocumentFormat.XLSX, limits)

    assert time.monotonic() - started < 5
    assert error.value.transient is False


def test_row_limit_is_shared_by_all_sheets(tmp_path):
    rows = "".join(f'<row r="{n}">{text_cell(f"A{n}", f"radek {n}")}</row>' for n in range(1, 7))
    path = tmp_path / "three-sheets.xlsx"
    write_xlsx(path, {"Prvni": rows, "Druhy": rows, "Treti": rows})
    limits = ExtractionLimits(max_pages=100, max_table_rows=10, max_characters=200_000)

    document = extract_document(path, DocumentFormat.XLSX, limits)

    assert "## Prvni" in document.markdown
    assert "## Druhy" in document.markdown
    assert "## Treti" not in document.markdown
    assert document.markdown.count("radek") == 10
    assert document.truncated


def test_sheets_left_out_after_the_row_limit_mark_the_document_truncated(tmp_path):
    rows = "".join(f'<row r="{n}">{text_cell(f"A{n}", f"radek {n}")}</row>' for n in range(1, 7))
    path = tmp_path / "two-sheets.xlsx"
    write_xlsx(path, {"Prvni": rows, "Druhy": rows})
    limits = ExtractionLimits(max_pages=100, max_table_rows=6, max_characters=200_000)

    document = extract_document(path, DocumentFormat.XLSX, limits)

    assert "## Druhy" not in document.markdown
    assert document.truncated
