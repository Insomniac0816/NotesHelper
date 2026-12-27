"""Writing systems with a font of their own in notes (task 9.7), and which characters of a
text belong to each. No Qt.

A setting keeps the student's choice as JSON, language to font name (``read_fonts``,
``write_fonts``). ``stretches`` cuts a text into the parts drawn in a chosen font; what no
part covers keeps the note font. The font is set per stretch, not only listed after the note
font: a font further down a list is never asked for a character an earlier one has, and
Segoe UI (Windows) has Cyrillic, Greek, Arabic and Hebrew of its own.

Chinese, Japanese and Korean share the ideographs and their punctuation. A text with kana in
it is taken as Japanese, any other as Chinese; if that language has no font chosen, the next
that has one takes them (``shared_language``).

Vietnamese and the like are not listed: they are written in Latin letters, the note font's.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from enum import StrEnum
from functools import cache
from typing import Final, NamedTuple


class Language(StrEnum):
    """In the order the Add menu shows them."""

    CHINESE = "chinese"
    JAPANESE = "japanese"
    KOREAN = "korean"
    ARABIC = "arabic"
    ARMENIAN = "armenian"
    BENGALI = "bengali"
    CYRILLIC = "cyrillic"
    DEVANAGARI = "devanagari"
    GEORGIAN = "georgian"
    GREEK = "greek"
    GUJARATI = "gujarati"
    GURMUKHI = "gurmukhi"
    HEBREW = "hebrew"
    KANNADA = "kannada"
    KHMER = "khmer"
    LAO = "lao"
    MALAYALAM = "malayalam"
    MYANMAR = "myanmar"
    ORIYA = "oriya"
    SINHALA = "sinhala"
    TAMIL = "tamil"
    TELUGU = "telugu"
    THAANA = "thaana"
    THAI = "thai"
    TIBETAN = "tibetan"


class About(NamedTuple):
    label: str
    sample: str  # a line in the language, for Settings
    chars: str  # its own characters, as the inside of a regular expression's [...]


ABOUT: Final[dict[Language, About]] = {
    # Its own: bopomofo. The ideographs are shared (``SHARED``).
    Language.CHINESE: About("Chinese", "課堂筆記 课堂笔记", r"\u3100-\u312f\u31a0-\u31bf"),
    Language.JAPANESE: About(
        "Japanese", "講義ノート ひらがな", r"\u3041-\u30ff\u31f0-\u31ff\uff66-\uff9f"
    ),
    Language.KOREAN: About(
        "Korean", "강의 노트", r"\u1100-\u11ff\u3131-\u318f\ua960-\ua97f\uac00-\ud7ff"
    ),
    Language.ARABIC: About(
        "Arabic",
        "ملاحظات المحاضرة",
        r"\u0600-\u06ff\u0750-\u077f\u0870-\u08ff\ufb50-\ufdff\ufe70-\ufefc",
    ),
    Language.ARMENIAN: About("Armenian", "Դասախոսության նշումներ", r"\u0530-\u058f\ufb13-\ufb17"),
    Language.BENGALI: About("Bengali", "বক্তৃতার নোট", r"\u0980-\u09ff"),
    Language.CYRILLIC: About(
        "Cyrillic (Russian, Ukrainian…)",
        "Конспект лекции",
        r"\u0400-\u052f\u1c80-\u1c8f\u2de0-\u2dff\ua640-\ua69f",
    ),
    Language.DEVANAGARI: About(
        "Devanagari (Hindi, Marathi…)", "व्याख्यान के नोट्स", r"\u0900-\u097f\ua8e0-\ua8ff"
    ),
    Language.GEORGIAN: About(
        "Georgian", "ლექციის ჩანაწერები", r"\u10a0-\u10ff\u1c90-\u1cbf\u2d00-\u2d2f"
    ),
    Language.GREEK: About("Greek", "Σημειώσεις διάλεξης", r"\u0370-\u03ff\u1f00-\u1fff"),
    Language.GUJARATI: About("Gujarati", "વ્યાખ્યાન નોંધો", r"\u0a80-\u0aff"),
    Language.GURMUKHI: About("Gurmukhi (Punjabi)", "ਲੈਕਚਰ ਨੋਟਸ", r"\u0a00-\u0a7f"),
    Language.HEBREW: About("Hebrew", "סיכום הרצאה", r"\u0590-\u05ff\ufb1d-\ufb4f"),
    Language.KANNADA: About("Kannada", "ಉಪನ್ಯಾಸ ಟಿಪ್ಪಣಿಗಳು", r"\u0c80-\u0cff"),
    Language.KHMER: About("Khmer", "កំណត់ត្រាមេរៀន", r"\u1780-\u17ff\u19e0-\u19ff"),
    Language.LAO: About("Lao", "ບັນທຶກບົດຮຽນ", r"\u0e80-\u0eff"),
    Language.MALAYALAM: About("Malayalam", "പ്രഭാഷണ കുറിപ്പുകൾ", r"\u0d00-\u0d7f"),
    Language.MYANMAR: About("Myanmar (Burmese)", "သင်ခန်းစာ မှတ်စု", r"\u1000-\u109f\uaa60-\uaa7f"),
    Language.ORIYA: About("Odia", "ବକ୍ତୃତା ଟିପ୍ପଣୀ", r"\u0b00-\u0b7f"),
    Language.SINHALA: About("Sinhala", "දේශන සටහන්", r"\u0d80-\u0dff"),
    Language.TAMIL: About("Tamil", "விரிவுரை குறிப்புகள்", r"\u0b80-\u0bff"),
    Language.TELUGU: About("Telugu", "ఉపన్యాస గమనికలు", r"\u0c00-\u0c7f"),
    Language.THAANA: About("Thaana (Dhivehi)", "ދިވެހި", r"\u0780-\u07bf"),
    Language.THAI: About("Thai", "บันทึกการบรรยาย", r"\u0e00-\u0e7f"),
    Language.TIBETAN: About("Tibetan", "སློབ་ཚན་ཟིན་བྲིས།", r"\u0f00-\u0fff"),
}
# Ideographs, and the punctuation and full-width forms set with them.
SHARED: Final = (
    r"\u2e80-\u2fdf\u3000-\u303f\u3200-\u4dbf\u4e00-\u9fff\uf900-\ufaff\ufe30-\ufe4f"
    r"\uff01-\uff65\uffe0-\uffe6\U00020000-\U000323af"
)
# Drawn with the character before: joiners, variation selectors, combining accents.
_JOINED: Final = r"\u0300-\u036f\u200c\u200d\ufe00-\ufe0f\U000e0100-\U000e01ef"
# A kana letter: "・" and "ー" are also seen in Chinese names and do not count.
_KANA: Final = re.compile(r"[\u3041-\u3096\u30a1-\u30fa\u31f0-\u31ff\uff66-\uff9d]")
_SHARED_NAME: Final = "shared"

# The languages with a font chosen: ``(language, font name)``, in the student's order.
LanguageFonts = tuple[tuple[Language, str], ...]


def read_fonts(stored: str) -> LanguageFonts:
    """The fonts in a stored setting. What cannot be read (a language of a newer version, a
    file edited by hand) is left out."""
    try:
        found = json.loads(stored) if stored else {}
    except ValueError:
        return ()
    if not isinstance(found, dict):
        return ()
    known = set(Language)
    return tuple(
        (Language(name), font.strip())
        for name, font in found.items()
        if name in known and isinstance(font, str) and font.strip()
    )


def write_fonts(fonts: Iterable[tuple[Language, str]]) -> str:
    """``fonts`` as the setting keeps them; "" for none."""
    chosen = {language.value: font for language, font in fonts}
    return json.dumps(chosen, ensure_ascii=False) if chosen else ""


@cache
def _pattern(languages: frozenset[Language]) -> re.Pattern[str]:
    parts = [(language.value, ABOUT[language].chars) for language in sorted(languages)]
    if languages & {Language.CHINESE, Language.JAPANESE, Language.KOREAN}:
        parts.append((_SHARED_NAME, SHARED))
    return re.compile("|".join(f"(?P<{n}>[{chars}][{chars}{_JOINED}]*)" for n, chars in parts))


def shared_language(text: str, languages: Iterable[Language]) -> Language | None:
    """Which of ``languages`` the ideographs of ``text`` are drawn as."""
    chosen = set(languages)
    first, second = Language.CHINESE, Language.JAPANESE
    if _KANA.search(text):
        first, second = second, first
    return next((x for x in (first, second, Language.KOREAN) if x in chosen), None)


def stretches(
    text: str, languages: Iterable[Language], whole: str | None = None
) -> list[tuple[int, int, Language]]:
    """The parts of ``text`` written in one of ``languages``, as ``(start, end, language)``
    in order. ``whole``: the row's full text, when ``text`` is a part of it or has some
    covered (study mode), so its ideographs do not change language."""
    chosen = frozenset(languages)
    if not chosen or text.isascii():
        return []
    shared = shared_language(text if whole is None else whole, chosen)
    found: list[tuple[int, int, Language]] = []
    for match in _pattern(chosen).finditer(text):
        name = match.lastgroup
        language = shared if name == _SHARED_NAME else Language(name or "")
        if language is None:
            continue
        start, end = match.span()
        if found and found[-1][1] == start and found[-1][2] is language:
            start = found.pop()[0]  # 講義ノート: ideographs, then kana, in one font
        found.append((start, end, language))
    return found
