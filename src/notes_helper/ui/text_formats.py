"""How inline formatting (task 6.4, ``core.marks``) looks on the page and in the inline
editor, and the bridge between marks and Qt's text.

Bold and italic are the font's own. Code is the system's fixed-width font and a formula a
serif italic, each on a ``surface_raised`` tint so its extent shows. A highlight (task
6.16) is its colour's theme token behind the text, over any code or formula tint. Every format also
records which formats it stands for (``FORMATS_PROPERTY``), so the editor reads marks
back from its document without guessing from fonts.

Qt counts text in UTF-16 units and Python in code points; the two differ after a
character outside the Basic Multilingual Plane (most emoji). ``to_qt`` and ``from_qt``
convert, so marks stay right in such text.

In study mode (task 6.17) a row draws ``core.study.display``'s text: ``study_ranges``
gives its look, the marks moved along with the text and each blank's own look.
"""

from __future__ import annotations

from collections.abc import Iterable
from functools import cache
from typing import Final

from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QTextCharFormat,
    QTextDocument,
    QTextFormat,
    QTextLayout,
)

from notes_helper.core.marks import (
    ORDER,
    Format,
    FormatSet,
    Mark,
    Marks,
    from_formats,
    highlight_of,
    runs,
)
from notes_helper.core.study import Display, Piece, Result
from notes_helper.ui.theme import current_tokens

FORMATS_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 64
MATH_FAMILIES: Final = ["Cambria Math", "STIX Two Math", "Times New Roman", "Times", "serif"]


@cache
def _code_family() -> str:
    return QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()


def char_format(formats: FormatSet) -> QTextCharFormat:
    """The look of text with ``formats`` (none: the plain text of the row)."""
    look = QTextCharFormat()
    look.setProperty(FORMATS_PROPERTY, ",".join(f.value for f in ORDER if f in formats))
    if Format.BOLD in formats:
        look.setFontWeight(QFont.Weight.Bold)
    if Format.ITALIC in formats:
        look.setFontItalic(True)
    if Format.CODE in formats or Format.MATH in formats:
        look.setBackground(QColor(current_tokens().surface_raised))
    if Format.CODE in formats:
        look.setFontFamilies([_code_family()])
    elif Format.MATH in formats:
        look.setFontFamilies(MATH_FAMILIES)
        look.setFontItalic(True)
    colour = highlight_of(formats)
    if colour is not None:
        look.setBackground(QColor(getattr(current_tokens(), colour.value)))
    return look


def formats_of(look: QTextCharFormat) -> FormatSet:
    """The formats a character format stands for (none for one ``char_format`` did not
    make)."""
    value = look.property(FORMATS_PROPERTY)
    if not isinstance(value, str) or not value:
        return frozenset()
    return frozenset(Format(name) for name in value.split(",") if name in Format)


def to_qt(text: str, index: int) -> int:
    """A Python index into ``text`` as a Qt (UTF-16) position."""
    return index + sum(1 for char in text[:index] if ord(char) > 0xFFFF)


def from_qt(text: str, position: int) -> int:
    """A Qt (UTF-16) position in ``text`` as a Python index."""
    units = 0
    for index, char in enumerate(text):
        if units >= position:
            return index
        units += 2 if ord(char) > 0xFFFF else 1
    return len(text)


def format_ranges(text: str, marks: Iterable[Mark]) -> list[QTextLayout.FormatRange]:
    """The formatted stretches of ``text`` as ranges for a ``QTextLayout``."""
    ranges = []
    at = 0
    for part, formats in runs(text, marks):
        if formats:
            span = QTextLayout.FormatRange()
            span.start = to_qt(text, at)
            span.length = to_qt(text, at + len(part)) - span.start
            span.format = char_format(formats)
            ranges.append(span)
        at += len(part)
    return ranges


def read_marks(document: QTextDocument) -> Marks:
    """The marks of a document whose formats ``char_format`` made, by Python index."""
    text = document.toPlainText()
    sets: list[FormatSet] = []
    block = document.begin()
    while block.isValid():
        if block != document.begin():
            sets.append(frozenset())  # the line break between blocks
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            if fragment.isValid():
                formats = formats_of(fragment.charFormat())
                sets.extend(formats for _ in fragment.text())
            it += 1
        block = block.next()
    return from_formats(sets[: len(text)])


def _study_look(piece: Piece, result: Result, colour: Format | None) -> QTextCharFormat:
    tokens = current_tokens()
    look = QTextCharFormat()
    if piece is Piece.ATTEMPT:
        look.setFontStrikeOut(True)
        look.setForeground(QColor(tokens.text_muted))
        return look
    if result is Result.RIGHT:
        look.setBackground(QColor(tokens.study_right))
    elif result is Result.WRONG:
        look.setBackground(QColor(tokens.study_wrong))
    elif colour is not None:  # covered, or revealed without an answer
        look.setBackground(QColor(getattr(tokens, colour.value)))
    look.setForeground(QColor(tokens.text))
    return look


def study_ranges(text: str, marks: Iterable[Mark], shown: Display) -> list[QTextLayout.FormatRange]:
    """The look of ``shown`` (study mode's version of ``text``) for a ``QTextLayout``:
    the text's own formats where it is unchanged, each blank's look over its pieces."""
    ranges = []

    def add(start: int, end: int, look: QTextCharFormat) -> None:
        span = QTextLayout.FormatRange()
        span.start = to_qt(shown.text, start)
        span.length = to_qt(shown.text, end) - span.start
        span.format = look
        ranges.append(span)

    at = 0
    for part, formats in runs(text, marks):
        if formats and Format.HIDDEN not in formats:  # hidden text is in a blank
            start = shown.place(at)
            add(start, start + len(part), char_format(formats))
        at += len(part)
    for piece in shown.spans:
        add(piece.start, piece.end, _study_look(piece.piece, piece.result, piece.colour))
    return ranges
