"""Letters, arrows and signs of the Symbol and Wingdings fonts, as Unicode. Must not import Qt.

PowerPoint and Word set "-->" as an arrow of Wingdings, and older files take Greek letters and
signs from Symbol. Neither font says which Unicode characters its glyphs are, so a file holds the
font's own code moved into the Private Use Area (U+F0DF), which shows as a box and cannot be
searched. One code is a different sign in each font (0xDF is an arrow left in Wingdings and a
double arrow down in Symbol), so the font's name decides.
"""

from __future__ import annotations

import re
from typing import Final

_SYMBOL_FONT: Final = re.compile(r"^symbol(?:mt|ps)?(?:$|[-,])", re.IGNORECASE)
_WINGDINGS_FONT: Final = re.compile(r"^wingdings(?:-?regular)?(?:$|[-,])", re.IGNORECASE)

# The Symbol font's letters (codes 0x41-0x5A and 0x61-0x7A) and signs (0xA1-0xD9).
_SYMBOL_UPPER: Final = "ΑΒΧ∆ΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ"  # noqa: RUF001
_SYMBOL_LOWER: Final = "αβχδεφγηιϕκλμνοπθρστυϖωξψζ"
_SYMBOL_SIGNS: Final = {
    0x22: "∀", 0x24: "∃", 0x27: "∋", 0x2D: "−", 0x40: "≅", 0x5C: "∴", 0x5E: "⊥", 0xA1: "ϒ",  # noqa: RUF001
    0xA2: "′", 0xA3: "≤", 0xA4: "⁄", 0xA5: "∞", 0xAB: "↔", 0xAC: "←", 0xAD: "↑", 0xAE: "→",  # noqa: RUF001
    0xAF: "↓", 0xB0: "°", 0xB1: "±", 0xB2: "″", 0xB3: "≥", 0xB4: "×", 0xB5: "∝", 0xB6: "∂",  # noqa: RUF001
    0xB7: "•", 0xB8: "÷", 0xB9: "≠", 0xBA: "≡", 0xBB: "≈", 0xBC: "…", 0xC4: "⊗", 0xC5: "⊕",
    0xC6: "∅", 0xC7: "∩", 0xC8: "∪", 0xC9: "⊃", 0xCA: "⊇", 0xCB: "⊄", 0xCC: "⊂", 0xCD: "⊆",  # noqa: RUF001
    0xCE: "∈", 0xCF: "∉", 0xD0: "∠", 0xD1: "∇", 0xD5: "∏", 0xD6: "√", 0xD7: "⋅", 0xD8: "¬",
    0xD9: "∧", 0xDA: "∨", 0xDB: "⇔", 0xDC: "⇐", 0xDD: "⇑", 0xDE: "⇒", 0xDF: "⇓", 0xE5: "∑",  # noqa: RUF001
    0xF2: "∫",
}  # fmt: skip
# Wingdings signs in ordinary text: Word types the arrows itself for "-->" and "<--".
WINGDINGS_SIGNS: Final = {
    0x4A: "☺", 0x4C: "☹", 0xA7: "▪", 0xA8: "◻", 0xD8: "➢", 0xDF: "←", 0xE0: "→", 0xE1: "↑",
    0xE2: "↓", 0xE3: "↖", 0xE4: "↗", 0xE5: "↙", 0xE6: "↘", 0xE7: "←", 0xE8: "➔",
    0xE9: "↑", 0xEA: "↓", 0xEF: "⇦", 0xF0: "⇨", 0xF1: "⇧", 0xF2: "⇩", 0xF3: "⬄", 0xFB: "✗",
    0xFC: "✓", 0xFE: "☑",
}  # fmt: skip


def symbol_sign(code: int) -> str | None:
    """The character of the Symbol font at ``code`` (0x20 to 0xFF), or None if not known."""
    if 0x41 <= code <= 0x5A:
        return _SYMBOL_UPPER[code - 0x41]
    if 0x61 <= code <= 0x7A:
        return _SYMBOL_LOWER[code - 0x61]
    return _SYMBOL_SIGNS.get(code) or (chr(code) if code < 0x7F else None)


def pdf_symbol(code: int, font: str) -> str:
    """The character for ``code`` (U+F020 to U+F0FF) drawn in the PDF font ``font``; the same
    private character when the font or the sign is not known. So are the signs of Wingdings that
    are bullets as a rule (a square, a tick): the tree builder drops those by that code."""
    if _SYMBOL_FONT.match(font):
        return symbol_sign(code - 0xF000) or chr(code)
    sign = WINGDINGS_SIGNS.get(code - 0xF000, "") if _WINGDINGS_FONT.match(font) else ""
    return sign if sign and 0xF0DF <= code <= 0xF0F3 else chr(code)
