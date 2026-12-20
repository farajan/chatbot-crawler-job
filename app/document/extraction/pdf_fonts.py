"""
Character maps for PDF fonts that were embedded without one.

Old Windows printer drivers (fonts named MSTT31…) and some converters name the glyphs of an embedded font after
the byte of the Windows code page and leave out the map to Unicode: glyph /GC8 (hexadecimal) or /G200 (decimal)
is byte 0xC8, "Č" in Windows-1250. PDFium then returns the raw character codes, which read as !"#$%&'… The map
is rebuilt from the glyph names, and the text is read again from the repaired copy.
"""
from __future__ import annotations

import io
import logging
import re
from pathlib import Path

import pikepdf

logger = logging.getLogger(__name__)

# The crawled websites are Czech: their documents come from Czech Windows
_CODE_PAGE = "cp1250"
_GLYPH_NAME = re.compile(r"G([0-9A-F]{1,3})")
# Their glyphs are pictures, not letters
_SYMBOL_FONT = re.compile(r"wingdings|webdings|symbol|dingbats", re.IGNORECASE)
_SIMPLE_FONTS = ("/Type1", "/MMType1", "/TrueType")


def with_character_maps(path: Path) -> bytes | None:
    """
    The PDF with a character map added to every font that names its glyphs after code page bytes,
    or None when there is no such font or the PDF cannot be repaired.
    """
    try:
        with pikepdf.open(path) as pdf:
            fonts = [(font, _codes_by_glyph_name(font)) for font in _fonts_without_character_map(pdf)]
            # One program made all fonts of the file: a font with clearly decimal names decides for the unclear ones
            decimal = any(_numbering(list(codes)) == "decimal" for _, codes in fonts)
            repaired = sum(_add_character_map(pdf, font, codes, decimal) for font, codes in fonts)
            if not repaired:
                return None
            output = io.BytesIO()
            pdf.save(output)
            return output.getvalue()
    except Exception as e:
        logger.debug("Cannot add character maps to %s: %r", path, e)
        return None


def glyph_bytes(names: list[str], decimal_when_unclear: bool = False) -> dict[str, int]:
    """The code page byte of every glyph name of one font that is named after one; empty for other fonts."""
    numbering = _numbering(names)
    if numbering is None:
        return {}
    if numbering == "unclear":
        numbering = "decimal" if decimal_when_unclear else "hexadecimal"
    base = 10 if numbering == "decimal" else 16
    values = {name: int(match.group(1), base) for name in names if (match := _GLYPH_NAME.fullmatch(name))}
    return values if all(value <= 0xFF for value in values.values()) else {}


def _numbering(names: list[str]) -> str | None:
    """
    Hexadecimal names always have two digits, decimal ones one to three. Two decimal digits alone can be either:
    "unclear". None when the names are not of this kind.
    """
    numbers = [match.group(1) for name in names if (match := _GLYPH_NAME.fullmatch(name))]
    if not numbers:
        return None
    two_digits = all(len(number) == 2 for number in numbers)
    if any(re.search("[A-F]", number) for number in numbers):
        return "hexadecimal" if two_digits else None
    return "unclear" if two_digits else "decimal"


def _fonts_without_character_map(pdf: pikepdf.Pdf) -> list[pikepdf.Dictionary]:
    """All simple fonts of the file, also those used only inside form XObjects."""
    fonts = []
    for obj in pdf.objects:
        if not isinstance(obj, pikepdf.Dictionary) or obj.get("/Type") != "/Font":
            continue
        if obj.get("/Subtype") not in _SIMPLE_FONTS or "/ToUnicode" in obj:
            continue
        if _SYMBOL_FONT.search(str(obj.get("/BaseFont", ""))):
            continue
        if isinstance(obj.get("/Encoding"), pikepdf.Dictionary):
            fonts.append(obj)
    return fonts


def _add_character_map(pdf: pikepdf.Pdf, font: pikepdf.Dictionary, codes: dict[str, list[int]], decimal: bool) -> bool:
    values = glyph_bytes(list(codes), decimal_when_unclear=decimal)
    characters = {}
    for name, value in values.items():
        character = _character(value)
        if character is not None:
            characters.update(dict.fromkeys(codes[name], character))
    if not characters:
        return False
    font.ToUnicode = pdf.make_stream(_cmap(characters))
    return True


def _codes_by_glyph_name(font: pikepdf.Dictionary) -> dict[str, list[int]]:
    """/Differences is [code name name … code name …]: each name takes the code after the previous one."""
    codes: dict[str, list[int]] = {}
    code = 0
    for item in font.Encoding.get("/Differences", pikepdf.Array()):
        if isinstance(item, int):
            code = item
        elif isinstance(item, pikepdf.Name):
            # Codes of simple fonts are single bytes
            if code <= 0xFF:
                codes.setdefault(str(item)[1:], []).append(code)
            code += 1
    return codes


def _character(value: int) -> str | None:
    """None for a byte that is no printable character in the code page; a space for any space (no-break too)."""
    if value < 0x20:
        return None
    try:
        character = bytes([value]).decode(_CODE_PAGE)
    except UnicodeDecodeError:
        return None
    if character.isspace():
        return " "
    return character if character.isprintable() else None


def _cmap(characters: dict[int, str]) -> bytes:
    """A ToUnicode CMap for one-byte character codes."""
    entries = [f"<{code:02X}> <{ord(character):04X}>" for code, character in sorted(characters.items())]
    # A bfchar block holds at most 100 entries
    blocks = [entries[i : i + 100] for i in range(0, len(entries), 100)]
    body = "\n".join(f"{len(block)} beginbfchar\n" + "\n".join(block) + "\nendbfchar" for block in blocks)
    return (
        "/CIDInit /ProcSet findresource begin\n"
        "12 dict begin\n"
        "begincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /Adobe-Identity-UCS def\n"
        "/CMapType 2 def\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        f"{body}\n"
        "endcmap\n"
        "CMapName currentdict /CMap defineresource pop\n"
        "end\n"
        "end\n"
    ).encode("ascii")
