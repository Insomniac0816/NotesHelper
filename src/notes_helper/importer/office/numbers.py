"""The numbers Office draws before list items and headings ("1.", "b)", "2.1"). They are not in
the text, so they are worked out here from the list settings. Must not import Qt."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Final
from xml.etree.ElementTree import Element

from notes_helper.importer.office.package import child, number, value

MAX_LEVEL: Final = 8  # Word and PowerPoint both have nine levels, from 0
_ROMAN: Final = (
    (1000, "m"),
    (900, "cm"),
    (500, "d"),
    (400, "cd"),
    (100, "c"),
    (90, "xc"),
    (50, "l"),
    (40, "xl"),
    (10, "x"),
    (9, "ix"),
    (5, "v"),
    (4, "iv"),
    (1, "i"),
)
_CHINESE: Final = "〇一二三四五六七八九"
_CHINESE_FORMATS: Final = frozenset(
    {
        "chineseCounting",
        "chineseCountingThousand",
        "ideographDigital",
        "japaneseCounting",
        "taiwaneseCounting",
        "taiwaneseCountingThousand",
    }
)


def letters(n: int) -> str:
    """1 is a, 26 is z, 27 is aa, 28 is bb: how Office goes on after z."""
    return chr(ord("a") + (n - 1) % 26) * ((n - 1) // 26 + 1)


def roman(n: int) -> str:
    out = ""
    for size, text in _ROMAN:
        while n >= size:
            out += text
            n -= size
    return out


def chinese(n: int) -> str:
    """Up to 99 in words (十二); above that, digit by digit."""
    if n >= 100:
        return "".join(_CHINESE[int(digit)] for digit in str(n))
    tens, ones = divmod(n, 10)
    if tens == 0:
        return _CHINESE[ones]
    return ("" if tens == 1 else _CHINESE[tens]) + "十" + (_CHINESE[ones] if ones else "")


def formatted(n: int, style: str) -> str:
    """``n`` in one of Word's number formats; a rare one is written in digits."""
    if n < 1:
        return str(n)
    formats: dict[str, Callable[[int], str]] = {
        "lowerLetter": letters,
        "upperLetter": lambda i: letters(i).upper(),
        "lowerRoman": roman,
        "upperRoman": lambda i: roman(i).upper(),
        "decimalZero": lambda i: f"{i:02d}",
    }
    if style in _CHINESE_FORMATS:
        return chinese(n)
    return formats.get(style, str)(n)


# --- PowerPoint ------------------------------------------------------------------------

_AUTO: Final = re.compile(
    r"^(arabic|alphaLc|alphaUc|romanLc|romanUc)(Period|ParenR|ParenBoth|Plain)$"
)
_AUTO_STYLE: Final = {
    "arabic": "decimal",
    "alphaLc": "lowerLetter",
    "alphaUc": "upperLetter",
    "romanLc": "lowerRoman",
    "romanUc": "upperRoman",
}


def slide_number_label(n: int, kind: str) -> str:
    """The label of a ``buAutoNum`` paragraph: "arabicPeriod" gives "3."."""
    match = _AUTO.match(kind)
    if match is None:
        return f"{n}."
    text = formatted(n, _AUTO_STYLE[match[1]])
    return {"Period": f"{text}.", "ParenR": f"{text})", "ParenBoth": f"({text})"}.get(
        match[2], text
    )


class SlideNumbers:
    """Counts one text box's numbered paragraphs, level by level."""

    def __init__(self) -> None:
        self._runs: dict[int, tuple[str, int, int]] = {}  # level: kind, start, last number

    def label(self, level: int, auto: Element | None) -> str:
        """The label of the next paragraph ("" if it has no number). A deeper list starts again
        after it; a paragraph with no number at the same level ends that level's list."""
        for deeper in [k for k in self._runs if k > level]:
            del self._runs[deeper]
        if auto is None:
            self._runs.pop(level, None)
            return ""
        kind, start = auto.get("type", "arabicPeriod"), number(auto.get("startAt"), 1)
        run = self._runs.get(level)
        n = run[2] + 1 if run is not None and run[:2] == (kind, start) else start
        self._runs[level] = (kind, start, n)
        return slide_number_label(n, kind)


# --- Word ------------------------------------------------------------------------------

_PLACE: Final = re.compile(r"%([1-9])")


@dataclass
class _Level:
    start: int = 1
    style: str = "decimal"
    text: str = ""
    # "Legal" numbering: every number in the label in digits (1.1 under an "I.").
    digits: bool = False


@dataclass
class _List:
    """An ``abstractNum``: how each level looks, and how far it has counted. Every ``num`` that
    uses it goes on counting, as in Word, unless it says to start again."""

    levels: dict[int, _Level] = field(default_factory=dict)
    counts: dict[int, int] = field(default_factory=dict)
    linked_style: str | None = None


@dataclass
class _Use:
    abstract: str
    restarts: dict[int, int] = field(default_factory=dict)  # level: number to start again at
    levels: dict[int, _Level] = field(default_factory=dict)  # levels this list draws its own way


class WordNumbers:
    """The lists of ``numbering.xml``. ``style_list`` gives the list id a list style names."""

    def __init__(self, root: Element | None, style_list: Callable[[str], str | None]) -> None:
        self._style_list = style_list
        self._lists: dict[str, _List] = {}
        self._uses: dict[str, _Use] = {}
        for element in root if root is not None else ():
            if element.tag == "w:abstractNum":
                self._lists[element.get("w:abstractNumId", "")] = _List(
                    levels=dict(_levels(element)),
                    linked_style=value(element, "w:numStyleLink"),
                )
            elif element.tag == "w:num":
                self._uses[element.get("w:numId", "")] = _read_use(element)

    def label(self, list_id: str, level: int) -> str | None:
        """Count the next paragraph of the list and return its label, "" for a bullet; None if
        there is no such list (``numId`` 0 takes a paragraph out of its style's list)."""
        found = self._find(list_id)
        if found is None:
            return None
        use, base = found
        level = max(0, min(level, MAX_LEVEL))
        look = self._look(use, base, level)
        if level in use.restarts:
            base.counts[level] = use.restarts.pop(level)
        else:
            base.counts[level] = base.counts.get(level, look.start - 1) + 1
        for deeper in [k for k in base.counts if k > level]:
            del base.counts[deeper]
        if look.style == "bullet":
            return ""

        def fill(match: re.Match[str]) -> str:
            at = int(match[1]) - 1
            shown = self._look(use, base, at)
            count = base.counts.setdefault(at, shown.start)
            return formatted(count, "decimal" if look.digits else shown.style)

        text = _PLACE.sub(fill, look.text) if look.style != "none" else ""
        return text.strip()

    def _find(self, list_id: str, depth: int = 0) -> tuple[_Use, _List] | None:
        use = self._uses.get(list_id)
        base = self._lists.get(use.abstract) if use is not None else None
        if use is None or base is None:
            return None
        if not base.levels and base.linked_style and depth < 4:
            linked = self._style_list(base.linked_style)
            return self._find(linked, depth + 1) if linked is not None else None
        return use, base

    @staticmethod
    def _look(use: _Use, base: _List, level: int) -> _Level:
        return use.levels.get(level) or base.levels.get(level) or _Level(text=f"%{level + 1}.")


def _levels(element: Element) -> Iterator[tuple[int, _Level]]:
    for found in element:
        if found.tag == "w:lvl":
            yield (
                number(found.get("w:ilvl")),
                _Level(
                    start=number(value(found, "w:start"), 1),
                    style=value(found, "w:numFmt") or "decimal",
                    text=value(found, "w:lvlText") or "",
                    digits=child(found, "w:isLgl") is not None,
                ),
            )


def _read_use(element: Element) -> _Use:
    use = _Use(value(element, "w:abstractNumId") or "")
    for override in element:
        if override.tag == "w:lvlOverride":
            level = number(override.get("w:ilvl"))
            start = value(override, "w:startOverride")
            if start is not None:
                use.restarts[level] = number(start, 1)
            use.levels.update(_levels(override))
    return use
