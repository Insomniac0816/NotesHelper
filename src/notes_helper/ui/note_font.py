"""The fonts note text is drawn in: the note font (task 6.11), one app-wide choice, and the
fonts for other languages (task 9.7), from the fonts installed on this computer. A notebook
can have a font of its own (task 9.8), used before both. No fonts are bundled for text. A
family that is no longer installed counts as not chosen, so an old settings file, or a backup
from another computer, never breaks a note.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from PySide6.QtGui import (
    QFont,
    QFontDatabase,
    QFontMetrics,
    QGuiApplication,
    QTextCharFormat,
    QTextLayout,
)

from notes_helper.core.languages import (
    ABOUT,
    Language,
    LanguageFonts,
    read_fonts,
    stretches,
)
from notes_helper.ui.text_formats import to_qt

# Shown beside the font list (6.15) so the student sees Latin and CJK in the family.
PREVIEW_TEXT: Final = "Lecture notes 1.2 — 講義筆記 講義ノート 강의 노트"

_System = QFontDatabase.WritingSystem
# What Qt calls each language's characters. A font for Chinese may hold only one of its two
# forms: the system fills in the characters it lacks.
_SYSTEMS: Final[dict[Language, tuple[QFontDatabase.WritingSystem, ...]]] = {
    Language.CHINESE: (_System.TraditionalChinese, _System.SimplifiedChinese),
    Language.JAPANESE: (_System.Japanese,),
    Language.KOREAN: (_System.Korean,),
    Language.ARABIC: (_System.Arabic,),
    Language.ARMENIAN: (_System.Armenian,),
    Language.BENGALI: (_System.Bengali,),
    Language.CYRILLIC: (_System.Cyrillic,),
    Language.DEVANAGARI: (_System.Devanagari,),
    Language.GEORGIAN: (_System.Georgian,),
    Language.GREEK: (_System.Greek,),
    Language.GUJARATI: (_System.Gujarati,),
    Language.GURMUKHI: (_System.Gurmukhi,),
    Language.HEBREW: (_System.Hebrew,),
    Language.KANNADA: (_System.Kannada,),
    Language.KHMER: (_System.Khmer,),
    Language.LAO: (_System.Lao,),
    Language.MALAYALAM: (_System.Malayalam,),
    Language.MYANMAR: (_System.Myanmar,),
    Language.ORIYA: (_System.Oriya,),
    Language.SINHALA: (_System.Sinhala,),
    Language.TAMIL: (_System.Tamil,),
    Language.TELUGU: (_System.Telugu,),
    Language.THAANA: (_System.Thaana,),
    Language.THAI: (_System.Thai,),
    Language.TIBETAN: (_System.Tibetan,),
}

_IDEOGRAPHS: Final = frozenset((Language.CHINESE, Language.JAPANESE, Language.KOREAN))


@dataclass(frozen=True)
class NoteFonts:
    """The note font, or the notebook's (None: the app's own), and the languages' fonts, all
    installed."""

    family: str | None = None
    languages: LanguageFonts = ()

    def families(self, default: Sequence[str]) -> list[str]:
        """The font list of a row: the note font, or ``default``, then the languages' fonts
        for text drawn in one font (a study blank, a graph's labels)."""
        first = [self.family] if self.family is not None else list(default)
        return list(dict.fromkeys([*first, *(font for _, font in self.languages)]))

    def stretches(self, text: str, whole: str | None = None) -> list[tuple[int, int, str]]:
        """The parts of ``text`` drawn in a language's font, as ``(start, end, font)``
        (``whole``: see ``core.languages.stretches``)."""
        fonts = dict(self.languages)
        return [(a, b, fonts[x]) for a, b, x in stretches(text, fonts, whole)]


def load_fallback_fonts() -> None:
    """Have the system find its fonts for Chinese, Japanese and Korean. The first text in one of
    them waits for that, for 0.3 s or more on Windows. So call this before the window shows:
    later it froze the app, just after its start, when Settings was prepared with its font
    preview. (On a thread it would still hold up every text in a font not used before.)"""
    QFontMetrics(QGuiApplication.font()).horizontalAdvance(PREVIEW_TEXT)


def installed_families() -> list[str]:
    """The font families installed on this computer, sorted, private ones left out."""
    families = (f for f in QFontDatabase.families() if not QFontDatabase.isPrivateFamily(f))
    return sorted(set(families), key=str.casefold)


def families_for(language: Language) -> list[str]:
    """The installed families that hold ``language``, sorted, private ones left out."""
    found = {f for system in _SYSTEMS[language] for f in QFontDatabase.families(system)}
    return sorted((f for f in found if not QFontDatabase.isPrivateFamily(f)), key=str.casefold)


def resolve_family(name: str) -> str | None:
    """``name`` if it is installed, else None: draw notes in the default font."""
    name = name.strip()
    if not name or not QFontDatabase.hasFamily(name):
        return None
    return name


def resolve_fonts(
    note_font: str, language_fonts: str, notebook_font: str | None = None
) -> NoteFonts:
    """The fonts to draw notes in, from the two stored settings and the notebook's own font.
    A font that is not installed is skipped."""
    found = ((x, resolve_family(font)) for x, font in read_fonts(language_fonts))
    languages = tuple((x, font) for x, font in found if font is not None)
    own = resolve_family(notebook_font or "")
    if own is None:
        return NoteFonts(resolve_family(note_font), languages)
    return NoteFonts(own, _beside(own, languages))


def _beside(own: str, languages: LanguageFonts) -> LanguageFonts:
    """The languages' fonts in a notebook whose own font is ``own``: it draws every language
    it holds, and the others keep the font chosen in Settings."""
    systems = set(QFontDatabase.writingSystems(own))
    held = {x for x, theirs in _SYSTEMS.items() if systems & set(theirs)}
    if Language.JAPANESE in held:
        held.add(Language.CHINESE)  # a row of kanji alone looks Chinese: it stays in ``own``
    left = tuple((x, font) for x, font in languages if x not in held)
    if not {x for x, _ in left} & _IDEOGRAPHS:
        return left
    # Named, or the characters they share would all go to the language that is left.
    return (*((x, own) for x in sorted(held & _IDEOGRAPHS)), *left)


def system_family(language: Language, base: QFont) -> str | None:
    """The font the system draws ``language`` in now, with ``base`` as the note font: what
    a language starts with when it is added. None if there is none to offer."""
    offered = families_for(language)
    layout = QTextLayout(ABOUT[language].sample, base)
    layout.beginLayout()
    layout.createLine()
    layout.endLayout()
    for run in layout.glyphRuns():
        if run.rawFont().familyName() in offered:
            return run.rawFont().familyName()
    return offered[0] if offered else None


def language_ranges(
    text: str, fonts: NoteFonts, whole: str | None = None
) -> list[QTextLayout.FormatRange]:
    """The languages' fonts over ``text``, for a ``QTextLayout``. They go before the ranges
    of its marks, so code and formulas keep their own fonts."""
    ranges = []
    found = fonts.stretches(text, whole)
    wide = bool(found) and max(text) > "\uffff"  # else Qt counts as Python does
    for start, end, font in found:
        span = QTextLayout.FormatRange()
        span.start = to_qt(text, start) if wide else start
        span.length = (to_qt(text, end) if wide else end) - span.start
        span.format = QTextCharFormat()
        span.format.setFontFamilies([font])
        ranges.append(span)
    return ranges


def fonts_html(text: str, fonts: NoteFonts) -> str:
    """``text`` as a label's rich text, each language in its font."""
    parts, at = [], 0
    for start, end, font in fonts.stretches(text):
        parts.append(html.escape(text[at:start]))
        style = html.escape(f"font-family: '{font}';", quote=True)
        parts.append(f'<span style="{style}">{html.escape(text[start:end])}</span>')
        at = end
    parts.append(html.escape(text[at:]))
    return "".join(parts)
