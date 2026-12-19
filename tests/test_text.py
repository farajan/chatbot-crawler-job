from app.document.extraction.text import clean_text


def test_clean_text_removes_nul_and_lone_surrogates():
    assert clean_text("  Poplatek\x00 za psa \ud800činí 500 Kč \n") == "Poplatek za psa činí 500 Kč"
