"""
Pages of mestocernosice.cz that are not crawled.

Half of the links on the site lead to copies of its pages: the same page in another look (zmena-vzhledu), with the
sitemap open (mapa-webu) or with the language set (lang). On 2026-12-22 they were 1 931 of 3 825 crawled
pages, and the chatbot stores them under the address of the page itself anyway (DEDUP_PARAMS in url_utils.py).

The list of names filtered by letter (pismeno) is no copy: it leads to the contact pages of the staff.
"""
import re

_COPIES = re.compile(r"[?&](?:lang|mapa-webu|zmena-vzhledu)=")


def skip_page(url: str) -> bool:
    return _COPIES.search(url) is not None
