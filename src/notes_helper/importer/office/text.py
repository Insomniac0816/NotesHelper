"""Text runs and equations as the plain text and Formula marks of a node. Must not import Qt.

Raised and lowered characters become Unicode ones where they exist ("H₂O"), as in a PDF import.
An equation is written on one line ("(a+b)/2", "√(x²+1)") with the Formula mark.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final
from xml.etree.ElementTree import Element

from notes_helper.core.marks import Format, Mark, Marks, normalise
from notes_helper.core.scripts import Script, script_of
from notes_helper.importer.office.package import child, value
from notes_helper.importer.symbol_fonts import WINGDINGS_SIGNS, symbol_sign


def symbol(char: str, font: str | None) -> str:
    """A private-use character of the Symbol or Wingdings font as the sign it shows."""
    code = ord(char) - 0xF000
    if not 0x20 <= code <= 0xFF:
        return char
    if font is not None and font.lower().startswith("wingdings"):
        return WINGDINGS_SIGNS.get(code, char)
    return symbol_sign(code) or char


class Text:
    """One paragraph being read: its characters, and which of them are a formula."""

    def __init__(self) -> None:
        self._chars: list[tuple[str, bool]] = []

    def add(self, text: str, script: Script | None = None, font: str | None = None) -> None:
        for char in text:
            shown = symbol(char, font)
            if script is not None:
                shown = script_of(shown, script) or shown
            self._chars.append((shown, False))

    def add_formula(self, text: str) -> None:
        self._chars += [(char, True) for char in text]

    def finish(self) -> tuple[str, Marks]:
        """The text with every run of white space (tabs, line breaks) as one space, and its
        Formula marks."""
        out: list[tuple[str, bool]] = []
        for char, formula in self._chars:
            if char.isspace():
                if out and out[-1][0] != " ":
                    out.append((" ", formula))
            else:
                out.append((char, formula))
        if out and out[-1][0] == " ":
            out.pop()
        spans: list[Mark] = []
        for i, (_, formula) in enumerate(out):
            if formula:
                spans.append(Mark(i, i + 1, Format.MATH))
        return "".join(char for char, _ in out), normalise(spans, len(out))


def with_label(label: str, text: str, marks: Marks) -> tuple[str, Marks]:
    """``text`` after its list number, the marks moved along."""
    if not label or not text:
        return text, marks
    shift = len(label) + 1
    moved = tuple(Mark(m.start + shift, m.end + shift, m.format) for m in marks)
    return f"{label} {text}", moved


# --- Equations -------------------------------------------------------------------------

_PROPERTIES: Final = "Pr"  # an element whose name ends in it only says how things look


def equation(element: Element) -> str:
    """An ``m:oMath`` (or any part of one) on one line."""
    return _all(element)


def _all(element: Element | None) -> str:
    return "".join(_one(e) for e in element) if element is not None else ""


def _part(element: Element, name: str) -> str:
    return _all(child(element, name)).strip()


def _setting(element: Element, properties: str, name: str, default: str) -> str:
    """A character set in the properties; there but empty means none is drawn."""
    found = child(element, properties, name)
    return default if found is None else found.get("m:val", "")


def _grouped(text: str) -> str:
    """In brackets, unless it reads as one thing: a word, a number, or bracketed already."""
    if len(text) <= 1 or all(c.isalnum() or c in ".,'′\u0302\u0304\u0305" for c in text):  # noqa: RUF001
        return text
    return text if _bracketed(text) else f"({text})"


def _bracketed(text: str) -> bool:
    if text[0] != "(" or text[-1] != ")":
        return False
    depth = 0
    for i, char in enumerate(text):
        depth += (char == "(") - (char == ")")
        if depth == 0:
            return i == len(text) - 1
    return False


def _script(text: str, kind: Script, sign: str) -> str:
    """ "²" where every character has a raised form, else "^(…)"."""
    if not text:
        return ""
    forms = [script_of(c, kind) for c in text if not c.isspace()]
    if all(forms):
        return "".join(f for f in forms if f)
    return f"{sign}{_grouped(text)}"


def _sub(text: str) -> str:
    return _script(text, Script.SUB, "_")


def _sup(text: str) -> str:
    return _script(text, Script.SUPER, "^")


def _rows(element: Element, row: str) -> Iterable[Element]:
    return (e for e in element if e.tag == row)


def _one(e: Element) -> str:
    match e.tag:
        case "m:r":
            return "".join(t.text or "" for t in e if t.tag in ("m:t", "w:t", "a:t"))
        case "m:f":
            return f"{_grouped(_part(e, 'm:num'))}/{_grouped(_part(e, 'm:den'))}"
        case "m:sSup":
            return _grouped(_part(e, "m:e")) + _sup(_part(e, "m:sup"))
        case "m:sSub":
            return _grouped(_part(e, "m:e")) + _sub(_part(e, "m:sub"))
        case "m:sSubSup":
            scripts = _sub(_part(e, "m:sub")) + _sup(_part(e, "m:sup"))
            return _grouped(_part(e, "m:e")) + scripts
        case "m:sPre":
            return _sub(_part(e, "m:sub")) + _sup(_part(e, "m:sup")) + _part(e, "m:e")
        case "m:rad":
            return f"{_sup(_part(e, 'm:deg'))}√{_grouped(_part(e, 'm:e'))}"
        case "m:nary":
            limits = _sub(_part(e, "m:sub")) + _sup(_part(e, "m:sup"))
            return f"{_setting(e, 'm:naryPr', 'm:chr', '∫')}{limits} {_part(e, 'm:e')}"
        case "m:limLow":
            return f"{_part(e, 'm:e')}{_sub(_part(e, 'm:lim'))}"
        case "m:limUpp":
            return f"{_part(e, 'm:e')}{_sup(_part(e, 'm:lim'))}"
        case "m:func":
            return f"{_part(e, 'm:fName')} {_part(e, 'm:e')}"
        case "m:d":
            between = _setting(e, "m:dPr", "m:sepChr", "|")
            inside = between.join(_all(part).strip() for part in _rows(e, "m:e"))
            opening = _setting(e, "m:dPr", "m:begChr", "(")
            return f"{opening}{inside}{_setting(e, 'm:dPr', 'm:endChr', ')')}"
        case "m:m":
            rows = (", ".join(_all(c).strip() for c in _rows(r, "m:e")) for r in _rows(e, "m:mr"))
            return f"[{'; '.join(rows)}]"
        case "m:eqArr":
            return "; ".join(_all(row).strip() for row in _rows(e, "m:e"))
        case "m:acc":
            accent = _setting(e, "m:accPr", "m:chr", "\u0302")
            return _part(e, "m:e") + ("\u0304" if accent == "\u00af" else accent)
        case "m:bar":
            over = value(e, "m:barPr", "m:pos", name="m:val") == "top"
            return "".join(c + ("\u0305" if over else "\u0332") for c in _part(e, "m:e"))
    return "" if e.tag.endswith(_PROPERTIES) else _all(e)
