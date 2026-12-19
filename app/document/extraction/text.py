"""
Text helpers shared by the extractors.
"""
from __future__ import annotations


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
