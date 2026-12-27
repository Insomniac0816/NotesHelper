"""Task 9.7: which characters belong to each language (``core.languages``), no Qt."""

from __future__ import annotations

import pytest

from notes_helper.core.languages import (
    ABOUT,
    Language,
    read_fonts,
    shared_language,
    stretches,
    write_fonts,
)

C, J, K, R, A = (
    Language.CHINESE,
    Language.JAPANESE,
    Language.KOREAN,
    Language.CYRILLIC,
    Language.ARABIC,
)


def _parts(text: str, *languages: Language, whole: str | None = None) -> list[tuple[str, Language]]:
    return [(text[a:b], x) for a, b, x in stretches(text, languages, whole)]


def test_a_mixed_sentence_is_cut_by_language() -> None:
    text = "Hi 講義 강의 Привет مرحبا end"
    assert _parts(text, C, K, R, A) == [("講義", C), ("강의", K), ("Привет", R), ("مرحبا", A)]
    assert _parts(text, R) == [("Привет", R)]  # only what was chosen
    assert _parts(text) == []
    assert _parts("plain text, 1.2", C, J, K, R) == []


@pytest.mark.parametrize("language", Language)
def test_every_language_has_a_name_and_a_sample_in_its_own_characters(language: Language) -> None:
    about = ABOUT[language]
    assert about.label
    covered = "".join(part for part, _ in _parts(about.sample, language))
    assert covered == about.sample.replace(" ", "")


def test_no_character_belongs_to_two_languages() -> None:
    for language in Language:
        for other in set(Language) - {language}:
            if {language, other} <= {C, J, K}:
                continue  # they share the ideographs
            assert _parts(ABOUT[language].sample, other) == [], (language, other)


def test_shared_ideographs_are_japanese_in_a_row_with_kana_else_chinese() -> None:
    assert _parts("講義", C, J) == [("講義", C)]
    assert _parts("東京、の大学。", C, J) == [("東京、の大学。", J)]
    # The order the student added them in does not matter.
    assert _parts("講義", J, C) == [("講義", C)]
    # Dots and dashes seen in Chinese names are not kana.
    assert shared_language("约翰・史密斯", (C, J)) is C


def test_one_font_of_the_two_takes_all_shared_ideographs() -> None:
    assert _parts("講義", J) == [("講義", J)]
    assert _parts("講義ノート", C) == [("講義", C)]
    assert _parts("韓國 한국", K) == [("韓國", K), ("한국", K)]


def test_a_covered_text_keeps_the_language_of_the_whole_row() -> None:
    assert _parts("東京 ___", C, J, whole="東京 の大学") == [("東京", J)]


def test_joined_and_rare_characters_stay_with_their_stretch() -> None:
    assert _parts("葛\U000e0100城", J) == [("葛\U000e0100城", J)]  # a variation selector
    assert _parts("क्\u200dष", Language.DEVANAGARI) == [("क्\u200dष", Language.DEVANAGARI)]
    assert _parts("а\u0301б", R) == [("а\u0301б", R)]  # noqa: RUF001
    assert _parts("a\U00020bb7b", C) == [("\U00020bb7", C)]
    assert _parts("e\u0301", R) == []  # an accent on a Latin letter


def test_the_stored_choice_round_trips_and_survives_a_bad_file() -> None:
    fonts = ((J, "Yu Gothic"), (C, 'Odd "name", 1; 楷体'))
    assert read_fonts(write_fonts(fonts)) == fonts
    assert write_fonts(()) == "" and read_fonts("") == ()
    for bad in ("{", "[1]", "3", '"x"', "null"):
        assert read_fonts(bad) == ()
    assert read_fonts('{"klingon": "A", "thai": 3, "greek": " ", "korean": "B"}') == ((K, "B"),)
