from datetime import date

import pytest

from app.client.rules import DocumentRules
from app.document.formats import DocumentFormat
from app.document.link_filter import SkipReason, filter_links
from app.document.links import DocumentLink

TODAY = date(2026, 12, 22)


def link(url: str, *pages: str, texts: tuple[str, ...] = ()) -> DocumentLink:
    return DocumentLink(url=url, format=DocumentFormat.PDF, source_pages=pages, link_texts=texts)


def kept(links: list[DocumentLink], rules: DocumentRules) -> list[str]:
    kept_links, _ = filter_links(links, rules, TODAY)
    return [kept_link.url for kept_link in kept_links]


def rules(**values) -> DocumentRules:
    return DocumentRules.model_validate(values)


def test_no_rules_keep_everything():
    links = [link("https://obec.cz/a.pdf", "https://obec.cz/archiv")]

    kept_links, skipped = filter_links(links, DocumentRules(), TODAY)

    assert kept_links == links
    assert not skipped


def test_documents_linked_only_from_excluded_pages_are_skipped():
    links = [
        link("https://obec.cz/old.pdf", "https://www.obec.cz/archiv/2010"),
        link("https://obec.cz/both.pdf", "https://obec.cz/archiv", "https://obec.cz/cenik"),
        link("https://obec.cz/current.pdf", "https://obec.cz/cenik"),
    ]

    kept_links, skipped = filter_links(links, rules(exclude_pages=["obec.cz/archiv*"]), TODAY)

    assert [kept_link.url for kept_link in kept_links] == ["https://obec.cz/both.pdf", "https://obec.cz/current.pdf"]
    assert skipped == {SkipReason.EXCLUDED_PAGE: 1}


def test_patterns_ignore_scheme_www_and_case():
    links = [link("https://obec.cz/a.pdf", "http://OBEC.cz/archiv/")]

    assert kept(links, rules(exclude_pages=["https://www.Obec.cz/Archiv*"])) == []


def test_patterns_match_decoded_query():
    links = [link("https://obec.cz/download.php?file=1&original=v%C3%BDkres%201.pdf")]

    assert kept(links, rules(exclude=["*original=výkres*"])) == []


def test_exclude_and_include_match_link_texts():
    links = [
        link("https://obec.cz/539139_2.1_ZCU.pdf", texts=("Výkres základního členění území",)),
        link("https://obec.cz/539139_2.2_HLV.pdf", texts=("Hlavní výkres",)),
        link("https://obec.cz/539139_text.pdf", texts=("Textová část",)),
    ]

    result = kept(links, rules(exclude=["*výkres*"], include=["hlavní výkres"]))

    assert result == ["https://obec.cz/539139_2.2_HLV.pdf", "https://obec.cz/539139_text.pdf"]


def test_include_wins_over_every_other_rule():
    links = [link("https://obec.cz/vyrocni_zprava_2025.pdf", "https://obec.cz/info")]

    result = kept(links, rules(exclude_pages=["obec.cz/info*"], exclude=["*zprava*"], include=["*vyrocni*zprava*"]))

    assert result == ["https://obec.cz/vyrocni_zprava_2025.pdf"]


def test_excluded_documents_are_skipped_wherever_they_are_linked():
    links = [link("https://obec.cz/vykresy/situace.pdf", "https://obec.cz/cenik")]

    kept_links, skipped = filter_links(links, rules(exclude=["*/vykresy/*"]), TODAY)

    assert kept_links == []
    assert skipped == {SkipReason.EXCLUDED_DOCUMENT: 1}


def test_a_link_without_known_pages_is_kept():
    assert kept([link("https://obec.cz/a.pdf")], rules(exclude_pages=["*"])) == ["https://obec.cz/a.pdf"]


MINUTES = rules(recent_pages=[{"pages": ["obec.cz/zapisy*"], "years": 2}])


@pytest.mark.parametrize(
    ("url", "texts", "is_kept"),
    [
        ("https://obec.cz/zapis_RM16_2026.pdf", (), True),
        ("https://obec.cz/zapis_2025.pdf", (), True),
        ("https://obec.cz/zapis_2024.pdf", (), False),
        ("https://obec.cz/zapis_16.pdf", ("Zápis z 3. 2. 2026",), True),
        ("https://obec.cz/download.php?file=1&original=02_2026_CL.pdf", (), True),
        # A numeric id is not a year, and neither is a directory
        ("https://obec.cz/evt_file.php?file=2031", (), False),
        ("https://obec.cz/2026/zapis_16.pdf", (), False),
        # Without a year it counts as old
        ("https://obec.cz/zapis_16.pdf", ("zápis",), False),
    ],
)
def test_recent_pages_keep_only_documents_from_recent_years(url, texts, is_kept):
    links = [link(url, "https://obec.cz/zapisy/rada", texts=texts)]

    assert kept(links, MINUTES) == ([url] if is_kept else [])


def test_recent_pages_can_keep_undated_documents():
    water = rules(recent_pages=[{"pages": ["obec.cz/voda*"], "years": 2, "keep_undated": True}])
    links = [
        link("https://obec.cz/cena_2026.pdf", "https://obec.cz/voda"),
        link("https://obec.cz/cena_2020.pdf", "https://obec.cz/voda"),
        link("https://obec.cz/provozni_rad.pdf", "https://obec.cz/voda"),
    ]

    assert kept(links, water) == ["https://obec.cz/cena_2026.pdf", "https://obec.cz/provozni_rad.pdf"]


def test_every_recent_rule_applies():
    two_rules = rules(
        recent_pages=[
            {"pages": ["obec.cz/zapisy*"], "years": 2},
            {"pages": ["obec.cz/studie*"], "years": 5, "keep_undated": True},
        ]
    )
    links = [
        link("https://obec.cz/zapis_2023.pdf", "https://obec.cz/zapisy"),
        link("https://obec.cz/strategie_2023.pdf", "https://obec.cz/studie"),
    ]

    assert kept(links, two_rules) == ["https://obec.cz/strategie_2023.pdf"]


def test_recent_pages_do_not_touch_other_pages():
    links = [link("https://obec.cz/navod_2010.pdf", "https://obec.cz/stavebni-urad")]

    assert kept(links, MINUTES) == ["https://obec.cz/navod_2010.pdf"]
