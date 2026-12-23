from datetime import date

import pytest

from app.clients.mestocernosice import keep_document, skip_page
from app.document.formats import DocumentFormat
from app.document.links import DocumentLink

TODAY = date(2026, 12, 22)
SITE = "https://www.mestocernosice.cz"


def link(url: str, *pages: str, texts: tuple[str, ...] = ()) -> DocumentLink:
    return DocumentLink(url=url, format=DocumentFormat.PDF, source_pages=set(pages), link_texts=set(texts))


def test_documents_of_ordinary_pages_are_kept():
    assert keep_document(link(f"{SITE}/cenik_2010.pdf", f"{SITE}/urad/stavebni-urad"), TODAY)


def test_documents_linked_only_from_excluded_pages_are_skipped():
    archive = f"{SITE}/samosprava/rozpocet/archiv-stranky-rozpocet"

    assert not keep_document(link(f"{SITE}/rozpocet_2015.pdf", archive), TODAY)
    assert keep_document(link(f"{SITE}/rozpocet_2015.pdf", archive, f"{SITE}/urad/stavebni-urad"), TODAY)


def test_drawings_are_skipped_by_link_text():
    drawing = link(f"{SITE}/539139_Z8_2.2_HLV.pdf", f"{SITE}/mesto", texts=("Hlavní výkres",))

    assert not keep_document(drawing, TODAY)


def test_always_keep_wins_over_excluded_pages_and_never_keep():
    flood_plan = link(
        f"{SITE}/PP_situace.pdf",
        f"{SITE}/urad/informace-a-agendy-odboru/odbor-vedeni-mesta",
        texts=("Povodňový plán města Černošice",),
    )

    assert keep_document(flood_plan, TODAY)


@pytest.mark.parametrize(
    ("url", "texts", "kept"),
    [
        (f"{SITE}/Zapis_RM23_2026.pdf", (), True),
        (f"{SITE}/zapis_2025.pdf", (), True),
        (f"{SITE}/zapis_2024.pdf", (), False),
        (f"{SITE}/zapis_16.pdf", ("Zápis z 3. 2. 2026",), True),
        (f"{SITE}/e_download.php?file=1&original=02_2026_CL.pdf", (), True),
        (f"{SITE}/Zapis_RM_20260115.pdf", (), True),
        # A numeric id is not a year, and neither is a directory; without a year a minute is old
        (f"{SITE}/evt_file.php?file=2031", (), False),
        (f"{SITE}/2026/zapis_16.pdf", ("zápis",), False),
    ],
)
def test_minutes_only_from_the_last_two_years(url, texts, kept):
    minutes = f"{SITE}/samosprava/vedeni-mesta/rada-mesta/archiv-zapisu-rady"

    assert keep_document(link(url, minutes, texts=texts), TODAY) is kept


@pytest.mark.parametrize(
    ("url", "kept"),
    [
        (f"{SITE}/kalkulace_vodneho_2026.pdf", True),
        (f"{SITE}/kalkulace_vodneho_2023.pdf", False),
        (f"{SITE}/provozni_rad_vodovodu.pdf", True),
    ],
)
def test_prices_from_the_last_two_years_and_undated_ones(url, kept):
    water = f"{SITE}/urad/informace-a-agendy-odboru/odbor-investic-a-spravy-majetku/vodne-a-stocne"

    assert keep_document(link(url, water), TODAY) is kept


def test_copies_of_pages_are_not_crawled():
    assert skip_page(f"{SITE}/urad/uredni-deska?lang=cs&mapa-webu=1")
    assert skip_page(f"{SITE}/urad/uredni-deska?lang=cs&zmena-vzhledu=1")
    assert skip_page(f"{SITE}/core/tpl/update.php?zmena-vzhledu=nocss")
    assert skip_page(f"{SITE}?lang=cs")


def test_pages_themselves_are_crawled():
    assert not skip_page(f"{SITE}/urad/uredni-deska")
    assert not skip_page(f"{SITE}/kontakty/mesto-a-mestsky-urad/jmenny-seznam?page=2&pismeno=K")
    assert not skip_page(f"{SITE}/mesto/language-skills-course")
