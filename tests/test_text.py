from app.document.extraction.text import clean_text, shorten


def test_clean_text_removes_nul_and_lone_surrogates():
    assert clean_text("  Poplatek\x00 za psa \ud800činí 500 Kč \n") == "Poplatek za psa činí 500 Kč"


def test_shorten_keeps_short_text():
    assert shorten("Poplatek za psa", 100) == "Poplatek za psa"


def test_shorten_cuts_long_text():
    assert shorten("Poplatek za psa činí 500 Kč", 12) == "Poplatek za"
