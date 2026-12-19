"""
Text helpers shared by the extractors.
"""
from __future__ import annotations

import codecs

from charset_normalizer import from_bytes
from crawl4ai.html2text import HTML2Text

# Czech websites that are not UTF-8 are almost always Windows-1250
_FALLBACK_ENCODING = "cp1250"


def decode_text(data: bytes) -> str:
    """Text files carry no encoding, so it is guessed: UTF-8 first, then by the content."""
    try:
        return data.removeprefix(codecs.BOM_UTF8).decode("utf-8")
    except UnicodeDecodeError:
        pass
    guess = from_bytes(data).best()
    if guess is not None:
        return str(guess)
    return data.decode(_FALLBACK_ENCODING, errors="replace")


def clean_text(text: str) -> str:
    """
    Makes text storable: PostgreSQL TEXT cannot hold NUL characters, and some libraries return
    lone surrogates that are not valid UTF-8.

    Must stay exactly as it is: any change alters the hash of every stored document,
    and the API would process (and charge) all of them again.
    """
    return text.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8").strip()


def shorten(text: str, max_characters: int) -> str:
    """The beginning of the text, at most max_characters long."""
    return text[:max_characters].rstrip()


def html_to_markdown(html: str) -> str:
    """
    The only place that depends on an internal module of crawl4ai (its copy of html2text);
    replace it with markdownify if an upgrade of crawl4ai removes it.
    """
    converter = HTML2Text()
    converter.body_width = 0  # no line wrapping
    converter.ignore_images = True
    return converter.handle(html)
