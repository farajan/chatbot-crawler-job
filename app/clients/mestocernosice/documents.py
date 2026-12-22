"""
Which documents linked from mestocernosice.cz are worth downloading.

A document is kept when:
1. its URL or link text matches ALWAYS_KEEP, or
2. it matches none of NEVER_KEEP, and at least one page that links it allows it.

A page allows a document unless the page is excluded, or the page is an archive and the document is old. The year
of a document is the newest year in its file name or link texts.

With these rules about 600 of the 9 750 document links are kept (analysis of the staging crawl of 2026-12-21).
A document left out is not marked as seen, so a version stored by an earlier crawl goes stale.

Patterns are shell-style (* and ?), matched lowercased against host + path + query, without https:// and www.,
and against the link texts.
"""
from __future__ import annotations

import fnmatch
import re
from datetime import date
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, unquote, urlparse

from app.document.links import DocumentLink

ALWAYS_KEEP = [
    # Annual report on requests for information, linked only from an excluded page
    "*vyrocni*zprava*",
    # Flood plans and the petition form are in excluded sections; the cemetery plan is called "situace"
    "*povodňový plán*",
    "*povodnovy*plan*",
    "*petice podle zákona*",
    "*umístění hrobů*",
    "*vzor prominutí*",
    "*ceník prací a dodávek*",
    "*analýza směsného*",
    "*dětská skupina*",
]

NEVER_KEEP = [
    # Drawings: next to no text
    "*výkres*",
    "*vykres*",
    "situace*",
    "* situace",
    "*_situace*",
    "*situační*",
    "*situacni*",
    "*koordinač*",
    "*koordinac*",
    "*půdorys*",
    "*pudorys*",
    "*pohled*",
    "*axonometri*",
    "*zákres*",
    "*grafická část*",
    "*grafická příloha*",
    "*grafická studie*",
    "*graficka?cast*",
    "*scan*",
    "*koncepce*infrastruktury*",
    "*koncepce uspořádání krajiny*",
    "schéma úprav",
    "*schéma ploch*",
    "řez ?",
    "*vzorové řezy*",
    "*panely*",
    # Annexes of the regulatory plans: parcels, farmland, built-up area, public works
    "dělení a scelování parcel",
    "zemědělský půdní fond",
    "současně zastavěné území",
    "veřejně prospěšné stavby",
    # Land-use plan changes 1 to 7, superseded by the full text after change 8
    "*/cern_up_z[1-5]*",
    "*/cern_up_pravni_stav_z1*",
    "*/cernosice_up_text_uplne_zneni_po_z2*",
    "*/01  cern_up_z1*",
    "*/03  cern_up_z1*",
    "*z3b up cernosice*",
    "*z4 up cernosice*",
    "*z6a up cernosice*",
    "*z6b up cernosice*",
    "*/539139_text.pdf",
    "*/539139_oduvodneni.pdf",
    "*/1_04_uzemni_plan_text_oop_1_2006*",
    "*/4_04_zakladni_urbanisticka_koncepce_sidla*",
    "*/cern_zprava_2016*",
    # Leases of city land to named people and companies
    "*nájemní smlouv*",
    "*pachtovní smlouv*",
    "*/ns 57?-2022*",
    "*/web_*dodatek*",
    "*/web_*najemni*",
    "*/web_ns *",
    "*sk-kazin*",
    # Accounting statements and invitations
    "*fin-2-12*",
    "*rozvaha*",
    "*výkaz*",
    "*přehled o peněžních tocích*",
    "*přehled o změnách*",
    "*příloha k účetní závěrce*",
    "*predikce*",
    "*pozvank*",
    "*pozvánk*",
]

EXCLUDED_PAGES = [
    # Answers to requests for information (2 300 documents)
    "mestocernosice.cz/urad/zakladni-a-povinne-udaje/poskytovani-informaci*",
    # Land-use plans of the other municipalities of the district (1 300 documents)
    "mestocernosice.cz/mesto/uzemni-planovani/up-rp-a-us-obci-v-orp-cernosice*",
    "up.mestocernosice.cz/*",
    # Budgets of past years, budget changes, budgets of the city's organizations
    "mestocernosice.cz/samosprava/rozpocet/archiv-*",
    "mestocernosice.cz/samosprava/rozpocet/rozpoctova-opatreni-*",
    "mestocernosice.cz/samosprava/rozpocet/prispevkove-organizace-*",
    # Finished projects, projects of other investors, the pool of ideas
    "mestocernosice.cz/samosprava/projekty-investice-a-dotace/projekty-dokoncene*",
    "mestocernosice.cz/samosprava/projekty-investice-a-dotace/projekty-jinych-investoru*",
    "mestocernosice.cz/samosprava/projekty-investice-a-dotace/zasobnik-napadu*",
    # Newsletter extras and minutes of its editorial board, surveys
    "mestocernosice.cz/mesto/informacni-list/co-se-do-il-neveslo*",
    "mestocernosice.cz/mesto/informacni-list/zapisy-redakcni-rady*",
    "mestocernosice.cz/mesto/pruzkumy*",
    # One-off news: power outages, train closures
    "mestocernosice.cz/prakticke-informace/aktuality-z-mesta-a-uradu/*",
    # Drawings of road works, studies already listed elsewhere, past events
    "mestocernosice.cz/samosprava/projekty-investice-a-dotace/komunikace-chodniky-voda-osvetleni-a-ostatni*",
    "mestocernosice.cz/samosprava/projekty-investice-a-dotace/studie-a-analyzy*",
    "mestocernosice.cz/samosprava/projekty-investice-a-dotace/strategicke-zamery*",
    "mestocernosice.cz/samosprava/projekty-investice-a-dotace/projekty-v-realizaci-old*",
    "mestocernosice.cz/mesto/kalendar-akci/*",
    # Land-use documents of the district and crisis management cards for the mayors of the district
    "mestocernosice.cz/mesto/uzemni-planovani/uzemne-planovaci-podklady-orp-cernosice*",
    "mestocernosice.cz/mesto/uzemni-planovani/uzemni-studie-orp*",
    "mestocernosice.cz/mesto/uzemni-planovani/mistni-referendum*",
    "mestocernosice.cz/urad/informace-a-agendy-odboru/odbor-vedeni-mesta*",
    # Minutes of committees, financial audits, binding opinions 2014-2024, fundraisers, old FAQ answers
    "mestocernosice.cz/samosprava/vedeni-mesta/rada-mesta/komise-rady-mesta*",
    "mestocernosice.cz/samosprava/vedeni-mesta/zastupitelstvo-mesta/vybory-zastupitelstva*",
    "mestocernosice.cz/samosprava/majetek-a-finance/financni-kontroly*",
    "mestocernosice.cz/urad/informace-a-agendy-odboru/odbor-zivotniho-prostredi/oddeleni-pece-o-krajinu*",
    "mestocernosice.cz/urad/informace-a-agendy-odboru/financni-odbor/verejne-sbirky*",
    "mestocernosice.cz/kontakty/adresar-socialnich-sluzeb/komunitni-plan-socialnich-sluzeb/pracovni-skupiny*",
    "mestocernosice.cz/prakticke-informace/casto-kladene-otazky/*",
    # The same documents for Ukrainians are linked from three pages; one is enough
    "mestocernosice.cz/prakticke-informace/informace-pro-ukrajince-v-cernosicich*",
    "mestocernosice.cz/prakticke-informace/potrebuji-si-zaridit/informace-pro-obcany-ukrajiny*",
]

# Minutes, resolutions and newsletters: only from the last 2 years; a document without a year is an old one
MINUTES_PAGES = [
    "mestocernosice.cz/samosprava/vedeni-mesta/rada-mesta*",
    "mestocernosice.cz/samosprava/vedeni-mesta/zastupitelstvo-mesta*",
    "mestocernosice.cz/mesto/informacni-list*",
]

# Water prices and analyses, grant results, budget, audits, projects: old years mislead, so only from the last
# 2 years; a document without a year is the current one (rules, price lists)
PRICES_PAGES = [
    "mestocernosice.cz/urad/informace-a-agendy-odboru/odbor-investic-a-spravy-majetku*",
    "mestocernosice.cz/samosprava/granty-1*",
    "mestocernosice.cz/samosprava/rozpocet*",
    "mestocernosice.cz/urad/zakladni-a-povinne-udaje*",
    "mestocernosice.cz/samosprava/projekty-investice-a-dotace*",
]

# Strategies and studies run for several years: from the last 3 years; one without a year is kept
STUDIES_PAGES = [
    "mestocernosice.cz/samosprava/studie-a-analyzy*",
]

# 2026, also as the start of a date written 20260115
_YEAR = re.compile(r"(?<!\d)(20\d{2})(?:[01]\d[0-3]\d)?(?!\d)")


def keep_document(link: DocumentLink, today: date) -> bool:
    texts = [_comparable(link.url), *(text.lower() for text in link.link_texts)]
    if _matches(texts, ALWAYS_KEEP):
        return True
    if _matches(texts, NEVER_KEEP):
        return False
    if not link.source_pages:  # nothing to judge by
        return True

    year = _newest_year(link)
    return any(_page_allows(page, year, today) for page in link.source_pages)


def _page_allows(page_url: str, year: int | None, today: date) -> bool:
    page = [_comparable(page_url)]
    if _matches(page, EXCLUDED_PAGES):
        return False
    if _matches(page, MINUTES_PAGES):
        return year is not None and year >= today.year - 1
    if _matches(page, PRICES_PAGES):
        return year is None or year >= today.year - 1
    if _matches(page, STUDIES_PAGES):
        return year is None or year >= today.year - 2
    return True


def _newest_year(link: DocumentLink) -> int | None:
    """From the file name, query values (download.php?original=zapis_2026.pdf) and link texts; not from numeric
    ids (file=2031) and not from directories. Future years are kept: a strategy 2023-2028 is current."""
    parsed = urlparse(link.url)
    file_name = PurePosixPath(unquote(parsed.path)).name
    query_values = [value for _, value in parse_qsl(parsed.query) if not value.isdigit()]
    years = [int(year) for text in [file_name, *query_values, *link.link_texts] for year in _YEAR.findall(text)]
    return max(years, default=None)


def _comparable(url: str) -> str:
    parsed = urlparse(url)
    comparable = (parsed.hostname or "").removeprefix("www.") + unquote(parsed.path).rstrip("/")
    if parsed.query:
        comparable += "?" + unquote(parsed.query)
    return comparable.lower()


def _matches(texts: list[str], patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(text, pattern) for text in texts for pattern in patterns)
