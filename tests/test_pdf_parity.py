"""
The text of a PDF must stay byte-identical to v1 (app/service/pdf_extractor.py before the restructuring).

Any difference changes the hash of every stored PDF, and the API would process (and charge) all of them again.
sample.pdf.v1.txt is the v1 output, recorded before v1 was removed.
"""
from app.document.extraction import extract_document
from app.document.extraction.model import ExtractionLimits
from app.document.formats import DocumentFormat
from app.document.page_content import to_page_content

LIMITS = ExtractionLimits(max_pages=100, max_table_rows=2000, max_characters=200_000, command_timeout_seconds=60)


def test_pdf_text_is_identical_to_v1(fixtures_dir):
    expected = (fixtures_dir / "sample.pdf.v1.txt").read_text(encoding="utf-8")

    document = extract_document(fixtures_dir / "sample.pdf", DocumentFormat.PDF, LIMITS)

    assert document.markdown == expected
    assert document.title == "Ceník poplatků 2026"


def test_pdf_summary_starts_with_title(fixtures_dir):
    document = extract_document(fixtures_dir / "sample.pdf", DocumentFormat.PDF, LIMITS)

    content = to_page_content(document)

    assert content.summary.startswith("Ceník poplatků 2026\n\n")
    assert "Poplatek za psa činí 500 Kč" in content.markdown


def test_long_document_is_shortened(fixtures_dir):
    limits = ExtractionLimits(max_pages=100, max_table_rows=2000, max_characters=20, command_timeout_seconds=60)

    document = extract_document(fixtures_dir / "sample.pdf", DocumentFormat.PDF, limits)

    assert document.markdown == "Ceník poplatků 2026"
    assert document.truncated
