import pytest

from app.document.extraction import extract_document
from app.document.extraction.model import ExtractionLimits
from app.document.extraction.pdf import is_readable, readable_text
from app.document.formats import DocumentFormat
from app.document.page_content import to_page_content
from app.exception.document_exceptions import ExtractionError


def test_pdf_text_and_title(fixtures_dir, limits):
    document = extract_document(fixtures_dir / "sample.pdf", DocumentFormat.PDF, limits)

    assert document.markdown == (
        "Ceník poplatků 2026\n"
        "Poplatek za psa činí 500 Kč za kalendářní rok.\n"
        "Úřední hodiny\n"
        "Pondělí a středa od 8 do 17 hodin, žádosti přijímá podatelna.\n"
        "Služba Cena\n"
        "Svoz odpadu 900 Kč\n"
        "Ověření podpisu 30 Kč"
    )
    assert document.title == "Ceník poplatků 2026"
    assert not document.truncated


def test_pdf_summary_starts_with_title(fixtures_dir, limits):
    document = extract_document(fixtures_dir / "sample.pdf", DocumentFormat.PDF, limits)

    assert to_page_content(document).summary.startswith("Ceník poplatků 2026\n\n")


def test_readable_text_joins_hyphenated_words_and_line_ends():
    assert readable_text("Akce pod otevře\ufffeným nebem\r\nza\x02číná\rv 8 h") == "Akce pod otevřeným nebem\nzačíná\nv 8 h"


def test_readable_text_drops_characters_that_are_not_text():
    assert readable_text("\uf0b7 bod\x01 jedna, soft\u00adhyphen\tkonec") == "bod jedna, softhyphen\tkonec"


def test_readable_text_drops_unknown_characters():
    assert readable_text("m\ufffdstský rozhlas v K\ufffd m\n\ufffd\ufffd \ufffd \ufffd\ufffd\nkonec") == "mstský rozhlas v K m\n\nkonec"


@pytest.mark.parametrize(
    ("text", "readable"),
    [
        ("Ze zasedání rady dne 21. 11. 2001", True),
        ("Svoz odpadu | 4 300 000 | 5 200 000 | -900 000", True),
        ("", True),
        ("!\" # $% !\"&' # ('%\" ' %) \"* \"$+ # (\"\"$", False),
        ("? 9 = > ' ?@A %%%% B@?CC%%% ' ADA@DDC?%E", False),
    ],
)
def test_is_readable(text, readable):
    assert is_readable(text) is readable


def test_pages_over_the_limit_are_not_read(fixtures_dir):
    limits = ExtractionLimits(max_pages=0, max_table_rows=2000, max_characters=200_000)

    with pytest.raises(ExtractionError, match="no text"):
        extract_document(fixtures_dir / "sample.pdf", DocumentFormat.PDF, limits)


def test_broken_pdf_is_permanent_error(tmp_path, limits):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7\nnot really a pdf")

    with pytest.raises(ExtractionError) as error:
        extract_document(path, DocumentFormat.PDF, limits)
    assert error.value.transient is False


def test_long_document_is_shortened(fixtures_dir):
    limits = ExtractionLimits(max_pages=100, max_table_rows=2000, max_characters=20)

    document = extract_document(fixtures_dir / "sample.pdf", DocumentFormat.PDF, limits)

    assert document.markdown == "Ceník poplatků 2026"
    assert document.truncated
