from pathlib import Path

import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name

from app.document.extraction import extract_document
from app.document.extraction.pdf_fonts import glyph_bytes, with_character_maps
from app.document.formats import DocumentFormat
from app.exception.document_exceptions import ExtractionError

TEXT = "Černošice – leden 2002, žádosti přijímá podatelna"
# A no-break space comes out as a space
TEXT_WITH_NO_BREAK_SPACE = "Kč\u00a0500"


def write_pdf(path: Path, lines: list[tuple[str, str]], base_font: str = "Helvetica") -> Path:
    """
    A PDF like those of old Windows printer drivers: each line in its own font whose glyphs are named after
    the Windows-1250 byte (hexadecimal /GC8 or decimal /G200), numbered 1, 2, 3… and without a ToUnicode map.
    """
    pdf = pikepdf.new()
    page = pdf.add_blank_page()
    fonts = Dictionary()
    content = b"BT 12 TL 72 720 Td\n"
    for index, (text, numbering) in enumerate(lines):
        data = text.encode("cp1250")
        glyphs = sorted(set(data))
        code = {byte: position + 1 for position, byte in enumerate(glyphs)}
        names = [Name(f"/G{byte:02X}" if numbering == "hex" else f"/G{byte}") for byte in glyphs]
        fonts[f"/F{index}"] = pdf.make_indirect(
            Dictionary(
                Type=Name.Font,
                Subtype=Name.Type1,
                BaseFont=Name(f"/{base_font}"),
                Encoding=Dictionary(Type=Name.Encoding, Differences=Array([1, *names])),
            )
        )
        content += f"/F{index} 12 Tf T* <".encode() + bytes(code[byte] for byte in data).hex().encode() + b"> Tj\n"
    page.Resources = Dictionary(Font=fonts)
    page.Contents = pdf.make_stream(content + b"ET")
    pdf.save(path)
    return path


def test_hexadecimal_glyph_names_are_repaired(tmp_path, limits):
    path = write_pdf(tmp_path / "hex.pdf", [(TEXT, "hex")])

    document = extract_document(path, DocumentFormat.PDF, limits)

    assert document.markdown == TEXT


def test_decimal_glyph_names_are_repaired(tmp_path, limits):
    path = write_pdf(tmp_path / "decimal.pdf", [(TEXT, "decimal")])

    document = extract_document(path, DocumentFormat.PDF, limits)

    assert document.markdown == TEXT


def test_no_break_space_becomes_space(tmp_path, limits):
    path = write_pdf(tmp_path / "space.pdf", [(TEXT, "hex"), (TEXT_WITH_NO_BREAK_SPACE, "hex")])

    document = extract_document(path, DocumentFormat.PDF, limits)

    assert document.markdown == f"{TEXT}\nKč 500"


def test_unclear_font_follows_the_decimal_fonts_of_the_file(tmp_path, limits):
    # "ABC 12" is bytes 65, 66, 67, 32, 49, 50: two digits only, readable as hexadecimal too
    path = write_pdf(tmp_path / "mixed.pdf", [(TEXT, "decimal"), ("ABC 12", "decimal")])

    document = extract_document(path, DocumentFormat.PDF, limits)

    assert document.markdown == f"{TEXT}\nABC 12"


def test_symbol_font_is_left_alone(tmp_path):
    path = write_pdf(tmp_path / "symbol.pdf", [(TEXT, "hex")], base_font="ABCDEF+Wingdings")

    assert with_character_maps(path) is None


def test_font_with_character_map_is_left_alone(fixtures_dir):
    assert with_character_maps(fixtures_dir / "sample.pdf") is None


def test_broken_pdf_is_not_repaired(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7\nnot really a pdf")

    assert with_character_maps(path) is None


def test_garbage_that_cannot_be_repaired_is_permanent_error(tmp_path, limits):
    # Glyph names that say nothing about the character, like those of a Ghostscript subset
    pdf = pikepdf.new()
    page = pdf.add_blank_page()
    font = pdf.make_indirect(
        Dictionary(
            Type=Name.Font,
            Subtype=Name.Type1,
            BaseFont=Name.Helvetica,
            Encoding=Dictionary(Differences=Array([33, *[Name(f"/glyph{i}") for i in range(10)]])),
        )
    )
    page.Resources = Dictionary(Font=Dictionary(F1=font))
    page.Contents = pdf.make_stream(b"BT /F1 12 Tf 72 720 Td (!\"# $%&' ()!\"# $%) Tj ET")
    path = tmp_path / "garbage.pdf"
    pdf.save(path)

    with pytest.raises(ExtractionError, match="not readable") as error:
        extract_document(path, DocumentFormat.PDF, limits)
    assert error.value.transient is False


@pytest.mark.parametrize(
    ("names", "decimal_when_unclear", "expected"),
    [
        (["GC8", "G65", "G9A"], False, {"GC8": 0xC8, "G65": 0x65, "G9A": 0x9A}),
        (["G200", "G101", "G32"], False, {"G200": 200, "G101": 101, "G32": 32}),
        (["G65", "G32"], False, {"G65": 0x65, "G32": 0x32}),
        (["G65", "G32"], True, {"G65": 65, "G32": 32}),
        (["G9", "G65"], False, {"G9": 9, "G65": 65}),
        (["space", "G65"], False, {"G65": 0x65}),
        (["space", "a"], False, {}),
        (["G300"], False, {}),
        (["G1A3"], False, {}),
    ],
)
def test_glyph_bytes(names, decimal_when_unclear, expected):
    assert glyph_bytes(names, decimal_when_unclear) == expected
