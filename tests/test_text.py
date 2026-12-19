from app.document.extraction.text import clean_text, decode_text, shorten


def test_clean_text_removes_nul_and_lone_surrogates():
    assert clean_text("  Poplatek\x00 za psa \ud800činí 500 Kč \n") == "Poplatek za psa činí 500 Kč"


def test_shorten_keeps_short_text():
    assert shorten("Poplatek za psa", 100) == "Poplatek za psa"


def test_shorten_cuts_long_text():
    assert shorten("Poplatek za psa činí 500 Kč", 12) == "Poplatek za"


def test_decode_text_utf8():
    assert decode_text("Poplatek za psa činí 500 Kč".encode()) == "Poplatek za psa činí 500 Kč"


def test_decode_text_utf8_with_bom():
    assert decode_text(b"\xef\xbb\xbf" + "Poplatek za psa činí 500 Kč".encode()) == "Poplatek za psa činí 500 Kč"


def test_decode_text_windows_1250():
    text = "Poplatek za psa činí 500 Kč. Úřední hodiny: pondělí a středa, žádosti přijímá podatelna."

    assert decode_text(text.encode("cp1250")) == text
