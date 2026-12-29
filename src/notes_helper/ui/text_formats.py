"""How inline formatting (task 6.4, ``core.marks``) looks on the page and in the inline
editor, and the bridge between marks and Qt's text.

Bold and italic are the font's own. Code is the system's fixed-width font on a
``surface_raised`` tint. A formula (task 7.23) is set as in LaTeX in the bundled STIX Two fonts
(``assets/fonts``, loaded by ``load_maths_fonts``): its letters in STIX Two Text's own italic,
digits, operators and function names upright in STIX Two Math (``core.formula.pieces``). Its
tint shows only while editing (``tint``), where it marks the formula's extent; LaTeX has
none. A highlight (task 6.16) is its colour's theme token behind the text, over any code or
formula tint. Every format also records which formats it stands for
(``FORMATS_PROPERTY``), so the editor reads marks back from its document without guessing
from fonts.

Qt counts text in UTF-16 units and Python in code points; the two differ after a
character outside the Basic Multilingual Plane (most emoji). ``to_qt`` and ``from_qt``
convert, so marks stay right in such text.

A link (task 9.9) is in the accent colour, underlined; one to a row that is gone (``broken`` says
so of its target) is muted and struck through.

In study mode (task 6.17) a row draws ``core.study.display``'s text: ``study_ranges``
gives its look, the marks moved along with the text and each blank's own look.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import cache
from importlib.resources import files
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

from notes_helper.core.formula import pieces
from notes_helper.core.marks import (
    ORDER,
    Format,
    FormatSet,
    Link,
    Mark,
    Marks,
    from_formats,
    highlight_of,
    link_of,
    runs,
)
from notes_helper.core.study import Display, Piece, Result
from notes_helper.ui.theme import ThemeTokens, current_tokens

FORMATS_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 64
Broken = Callable[[int], bool]  # whether the row a link leads to is gone
MATH_FAMILIES: Final = ["STIX Two Math", "Cambria Math", "Times New Roman", "Times", "serif"]
# The letters of a formula: STIX Two Text's own italic, not Qt's slanted upright letters.
MATH_ITALIC_FAMILIES: Final = ["STIX Two Text", *MATH_FAMILIES]
MATH_FONT_FILES: Final = ("STIXTwoMath-Regular.otf", "STIXTwoText-Italic.otf")


@cache
def load_maths_fonts() -> tuple[str, ...]:
    """Add the bundled maths fonts to Qt's font database (once; needs a ``QGuiApplication``)
    and return the families they gave. A missing file leaves the system fonts in
    ``MATH_FAMILIES`` to stand in."""
    folder = files("notes_helper.ui").joinpath("assets", "fonts")
    found: list[str] = []
    for name in MATH_FONT_FILES:
        try:
            data = folder.joinpath(name).read_bytes()
        except OSError:
            continue
        font_id = QFontDatabase.addApplicationFontFromData(data)
        if font_id >= 0:
            found += QFontDatabase.applicationFontFamilies(font_id)
    return tuple(dict.fromkeys(found))


@cache
def math_font_file() -> str | None:
    """The bundled STIX Two Math file, for drawing typed equations (task 7.24); None if
    it is missing (the drawing then uses the equation renderer's own copy)."""
    path = files("notes_helper.ui").joinpath("assets", "fonts", MATH_FONT_FILES[0])
    return str(path) if path.is_file() else None


@cache
def code_family() -> str:
    return QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()


def char_format(
    formats: FormatSet,
    *,
    italic: bool = False,
    tint: bool = True,
    tokens: ThemeTokens | None = None,
    broken: Broken | None = None,
) -> QTextCharFormat:
    """The look of text with ``formats`` (none: the plain text of the row). In a formula,
    ``italic`` is for its letters (``core.formula.pieces``), and ``tint`` puts the
    ``surface_raised`` tint behind it (in edit mode; code always has it). ``tokens``: the
    colours to use (None: the app's theme now; PDF export passes paper's)."""
    tokens = tokens or current_tokens()
    look = QTextCharFormat()
    names = [f.value for f in ORDER if f in formats]
    link = link_of(formats)
    if link is not None:
        names.append(f"{link.value}:{link.target}")
        if broken is not None and broken(link.target):
            look.setForeground(QColor(tokens.text_muted))
            look.setFontStrikeOut(True)
        else:
            look.setForeground(QColor(tokens.accent))
            look.setFontUnderline(True)
    look.setProperty(FORMATS_PROPERTY, ",".join(names))
    if Format.BOLD in formats:
        look.setFontWeight(QFont.Weight.Bold)
    if Format.ITALIC in formats:
        look.setFontItalic(True)
    if Format.CODE in formats or (Format.MATH in formats and tint):
        look.setBackground(QColor(tokens.surface_raised))
    if Format.CODE in formats:
        look.setFontFamilies([code_family()])
    elif Format.MATH in formats:
        load_maths_fonts()
        math_look(look, italic=italic)
    colour = highlight_of(formats)
    if colour is not None:
        look.setBackground(QColor(getattr(tokens, colour.value)))
    return look


def math_look(look: QTextCharFormat, *, italic: bool) -> None:
    """Set ``look``'s font to a formula's: italic letters, or the upright rest."""
    look.setFontFamilies(MATH_ITALIC_FAMILIES if italic else MATH_FAMILIES)
    look.setFontItalic(italic)


def formatted_pieces(
    text: str,
    formats: FormatSet,
    *,
    tint: bool = True,
    tokens: ThemeTokens | None = None,
    broken: Broken | None = None,
) -> list[tuple[int, int, QTextCharFormat]]:
    """The looks of ``text`` (one run of ``formats``) as ``(start, end, look)``: one piece,
    or a formula's italic and upright pieces (``tokens``: see ``char_format``)."""
    if Format.MATH not in formats or Format.CODE in formats:
        return [(0, len(text), char_format(formats, tint=tint, tokens=tokens, broken=broken))]
    return [
        (
            p.start,
            p.end,
            char_format(formats, italic=p.italic, tint=tint, tokens=tokens, broken=broken),
        )
        for p in pieces(text)
    ]


def formats_of(look: QTextCharFormat) -> FormatSet:
    """The formats a character format stands for (none for one ``char_format`` did not
    make)."""
    value = look.property(FORMATS_PROPERTY)
    if not isinstance(value, str) or not value:
        return frozenset()
    names = value.split(",")
    links = (name.removeprefix("link:") for name in names if name.startswith("link:"))
    return frozenset(
        [*(Format(name) for name in names if name in Format), *(Link(int(to)) for to in links)]
    )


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


def format_ranges(
    text: str, marks: Iterable[Mark], *, tint: bool = True, broken: Broken | None = None
) -> list[QTextLayout.FormatRange]:
    """The formatted stretches of ``text`` as ranges for a ``QTextLayout`` (``tint``, ``broken``:
    see ``char_format``)."""
    ranges = []
    at = 0
    for part, formats in runs(text, marks):
        if formats:
            for start, end, look in formatted_pieces(part, formats, tint=tint, broken=broken):
                span = QTextLayout.FormatRange()
                span.start = to_qt(text, at + start)
                span.length = to_qt(text, at + end) - span.start
                span.format = look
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


def study_ranges(
    text: str,
    marks: Iterable[Mark],
    shown: Display,
    *,
    tint: bool = False,
    broken: Broken | None = None,
) -> list[QTextLayout.FormatRange]:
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
            for piece_start, piece_end, look in formatted_pieces(
                part, formats, tint=tint, broken=broken
            ):
                add(start + piece_start, start + piece_end, look)
        at += len(part)
    for piece in shown.spans:
        add(piece.start, piece.end, _study_look(piece.piece, piece.result, piece.colour))
    return ranges
