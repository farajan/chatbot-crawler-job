from app.document.extraction import EXTRACTORS, load_extractor
from app.document.formats import FORMAT_SPECS, DocumentFormat, format_from_url


def test_format_from_url_path_extension():
    assert format_from_url("https://example.com/files/cenik.pdf") is DocumentFormat.PDF


def test_format_from_url_ignores_letter_case():
    assert format_from_url("https://example.com/files/CENIK.PDF") is DocumentFormat.PDF


def test_format_from_url_query_value():
    url = "https://www.mestocernosice.cz/e_download.php?file=data/editor/636cs_4.pdf&original=ILCO.pdf"
    assert format_from_url(url) is DocumentFormat.PDF


def test_format_from_url_unknown_extension():
    assert format_from_url("https://example.com/files/archive.zip") is None
    assert format_from_url("https://example.com/download.php?id=5") is None
    assert format_from_url("https://example.com/") is None


def test_every_format_has_spec_and_extractor():
    assert set(FORMAT_SPECS) == set(DocumentFormat)
    assert set(EXTRACTORS) == set(DocumentFormat)


def test_every_extractor_can_be_loaded():
    for document_format in DocumentFormat:
        assert callable(load_extractor(document_format))
