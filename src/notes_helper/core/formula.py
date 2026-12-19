"""Inline maths, as in LaTeX (task 7.23). Must not import Qt.

- **Look.** ``pieces`` splits a formula's text into the stretches drawn in italic (Latin
  letters and lowercase Greek, each a variable) and the rest drawn upright (digits,
  operators, brackets, uppercase Greek and function names such as sin and lim), as LaTeX
  sets ``$\\sin x + \\Gamma(2)$``.
- **Typing.** ``typed_formula`` finds the ``$...$`` that a ``$`` just typed closes, so the
  editor can turn it into a Formula mark. Prices and lone dollars are left alone: there is
  no space just inside either dollar sign, nothing is empty (``$$``), and an escaped ``\\$``
  never counts, nor a dollar sign right before a digit.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from notes_helper.core.marks import Format, Mark, Marks, formats_per_char, from_formats, with_format

# Upright names, as LaTeX's \sin, \lim... (a whole run of letters, never part of a word).
FUNCTION_NAMES: Final = frozenset(
    {
        "sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan",
        "sinh", "cosh", "tanh", "coth", "lim", "liminf", "limsup", "log", "ln", "lg",
        "exp", "max", "min", "sup", "inf", "det", "dim", "ker", "deg", "gcd", "arg",
        "mod", "Pr", "hom",
    }
)  # fmt: skip


def _italic(char: str) -> bool:
    """A variable letter: Latin, or lowercase Greek (uppercase Greek is upright in LaTeX)."""
    if not char.isalpha():
        return False
    name = unicodedata.name(char, "")
    if name.startswith("LATIN "):
        return True
    return name.startswith("GREEK SMALL LETTER") or (name.startswith("GREEK") and "SYMBOL" in name)


@dataclass(frozen=True)
class Piece:
    start: int
    end: int
    italic: bool


def pieces(text: str) -> list[Piece]:
    """``text`` (a formula) as stretches, italic or upright, covering all of it in order."""
    flags = [False] * len(text)
    at = 0
    while at < len(text):
        if not text[at].isalpha():
            at += 1
            continue
        end = at
        while end < len(text) and text[end].isalpha():
            end += 1
        if text[at:end] not in FUNCTION_NAMES:
            for i in range(at, end):
                flags[i] = _italic(text[i])
        at = end
    found: list[Piece] = []
    for i, flag in enumerate(flags):
        if found and found[-1].italic == flag:
            found[-1] = Piece(found[-1].start, i + 1, flag)
        else:
            found.append(Piece(i, i + 1, flag))
    return found


@dataclass(frozen=True)
class TypedFormula:
    start: int  # index of the opening "$"
    end: int  # index of the closing "$"


def typed_formula(text: str, close: int) -> TypedFormula | None:
    """The ``$...$`` that the ``$`` at ``close`` in ``text`` (just typed) closes, or None.

    Left alone: no opening ``$`` on the row, an empty formula (``$$``), a space just inside
    either dollar sign ("$5 and $10" stays a price), a digit right after the closing dollar
    sign, a doubled or escaped dollar sign."""
    if not 0 < close < len(text) or text[close] != "$":
        return None
    if text[close - 1] == "\\":
        return None
    opening = text.rfind("$", 0, close)
    while opening > 0 and text[opening - 1] == "\\":
        opening = text.rfind("$", 0, opening - 1)
    if opening < 0:
        return None
    inner = text[opening + 1 : close]
    if not inner or inner != inner.strip() or "\n" in inner:
        return None
    if opening > 0 and text[opening - 1] == "$":
        return None
    if close + 1 < len(text) and text[close + 1].isdigit():
        return None  # a closing dollar right before a digit is a price
    return TypedFormula(opening, close)


def apply_typed(text: str, marks: Iterable[Mark], found: TypedFormula) -> tuple[str, Marks] | None:
    """``text`` and its ``marks`` once ``found`` becomes a formula: both dollar signs gone,
    the text between them marked Formula (keeping its other formats). None if any of it is
    in a code mark: code is never converted."""
    sets = formats_per_char(len(text), marks)
    if any(Format.CODE in s for s in sets[found.start : found.end + 1]):
        return None
    inner = [with_format(s, Format.MATH) for s in sets[found.start + 1 : found.end]]
    new_sets = [*sets[: found.start], *inner, *sets[found.end + 1 :]]
    new_text = text[: found.start] + text[found.start + 1 : found.end] + text[found.end + 1 :]
    return new_text, from_formats(new_sets)
