"""Subscripts and superscripts as Unicode characters (tasks 7.2 and 7.20). Must not import Qt.

The PDF importer turns raised and lowered characters into these (``importer.scripts``), and
the editor's Subscript and Superscript keys type them, so typed and imported formulas look
alike and the same search finds both. Only digits, plus, minus, brackets and a raised n have
a Unicode form.

``convert`` is what the keys do over a selection: every character that has a form becomes
that kind of script, and if every one already was, they all turn back into normal
characters. A script is one character, as the character it replaces, so the text keeps its
length and the formatting marks stay where they were.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

SUPER: Final = dict(zip("0123456789+-\u2212\u2013()n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁻⁽⁾ⁿ", strict=True))
SUB: Final = dict(zip("0123456789+-\u2212\u2013()", "₀₁₂₃₄₅₆₇₈₉₊₋₋₋₍₎", strict=True))
# Back to the keyboard's characters: a typed minus is the hyphen key.
_PLAIN: Final = {
    script: plain
    for table in (SUPER, SUB)
    for plain, script in table.items()
    if plain not in "\u2212\u2013"
}


class Script(StrEnum):
    SUB = "subscript"
    SUPER = "superscript"


LABELS: Final = {Script.SUB: "Subscript", Script.SUPER: "Superscript"}
NO_FORM_MESSAGES: Final = {
    Script.SUB: "Only digits, + \u2212 ( ) have a subscript form; the other characters stay as "
    "they are.",
    Script.SUPER: "Only digits, + \u2212 ( ) and n have a superscript form; the other characters "
    "stay as they are.",
}


def _table(kind: Script) -> dict[str, str]:
    return SUB if kind is Script.SUB else SUPER


def plain(char: str) -> str:
    """``char`` as a normal character: a sub- or superscript turned back, else itself."""
    return _PLAIN.get(char, char)


def script_of(char: str, kind: Script) -> str | None:
    """``char`` (normal or either kind of script) as a ``kind`` script, or None if it has no
    such form."""
    if char in _table(kind).values():
        return char
    return _table(kind).get(plain(char))


def is_script(char: str, kind: Script) -> bool:
    return char in _table(kind).values()


@dataclass(frozen=True)
class Converted:
    text: str
    back: bool  # turned back into normal characters
    no_form: bool  # a character that can be one had no form and stayed as it was


def convert(text: str, kind: Script) -> Converted:
    """``text`` (a selection) with every character that has a form as a ``kind`` script; or,
    if every character that has one already is, with those turned back to normal. Spaces
    are not counted as missing a form."""
    forms = [script_of(c, kind) for c in text]
    if any(forms) and all(is_script(c, kind) for c, f in zip(text, forms, strict=True) if f):
        return Converted("".join(plain(c) for c in text), back=True, no_form=False)
    out = "".join(f or c for c, f in zip(text, forms, strict=True))
    missing = any(f is None and not c.isspace() for c, f in zip(text, forms, strict=True))
    return Converted(out, back=False, no_form=missing)
