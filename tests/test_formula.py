"""Inline maths (task 7.23) without Qt: the LaTeX look of a formula's text, the ``$...$``
typing rule, and the import's Formula stretches from maths fonts."""

# ruff: noqa: RUF001

from __future__ import annotations

from itertools import pairwise

import pytest

from notes_helper.core.formula import Piece, apply_typed, pieces, typed_formula
from notes_helper.core.marks import Format, Mark
from notes_helper.importer.maths import document_maths_fonts, formula_spans

M, C, B = Format.MATH, Format.CODE, Format.BOLD

# The look


def _italic(text: str) -> str:
    """``text`` with its italic characters, and "." for each upright one."""
    flags = [False] * len(text)
    for piece in pieces(text):
        flags[piece.start : piece.end] = [piece.italic] * (piece.end - piece.start)
    return "".join(c if f else "." for c, f in zip(text, flags, strict=True))


def test_letters_are_italic_and_digits_and_operators_upright() -> None:
    assert _italic("x^2 + 3y = 10") == "x......y....."
    assert pieces("ab+1") == [Piece(0, 2, True), Piece(2, 4, False)]


@pytest.mark.parametrize(
    ("text", "italic"),
    [
        ("sin x", "....x"),
        ("lim f(n)", "....f.n."),
        ("log ln exp max min", "." * 18),
        ("sinx", "sinx"),  # not a function name: four variables
        ("αβΓΔ", "αβ.."),  # uppercase Greek is upright, as in LaTeX
        ("σ²", "σ."),
    ],
)
def test_function_names_and_uppercase_greek_are_upright(text: str, italic: str) -> None:
    assert _italic(text) == italic


def test_pieces_cover_the_whole_formula() -> None:
    assert pieces("") == []
    found = pieces("f(x) = sin(2πx)")
    assert found[0].start == 0 and found[-1].end == len("f(x) = sin(2πx)")
    assert all(a.end == b.start for a, b in pairwise(found))


# Typing $...$


@pytest.mark.parametrize(
    ("text", "close", "span"),
    [
        ("so $x^2$", 7, (3, 7)),
        ("$a+b$", 4, (0, 4)),
        ("$\\sigma$", 7, (0, 7)),
    ],
)
def test_a_closing_dollar_makes_a_formula(text: str, close: int, span: tuple[int, int]) -> None:
    found = typed_formula(text, close)
    assert found is not None and (found.start, found.end) == span


@pytest.mark.parametrize(
    ("text", "close"),
    [
        ("costs $5 and $", 13),  # a space just inside the closing dollar: prices
        ("$ x$", 3),  # a space just inside the opening dollar
        ("$$", 1),  # empty
        ("one $", 4),  # nothing to close
        ("$$x$", 3),  # a doubled dollar opens nothing
        ("\\$x$", 3),  # an escaped dollar opens nothing
        ("$x\\$", 3),  # nor closes
        ("$5,$6", 3),  # a digit right after the closing dollar: a price
    ],
)
def test_prices_and_lone_dollars_are_left_alone(text: str, close: int) -> None:
    assert typed_formula(text, close) is None


def test_the_formula_keeps_its_other_formats_and_loses_its_dollars() -> None:
    text = "a $xy$ b"
    found = typed_formula(text, 5)
    assert found is not None
    result = apply_typed(text, (Mark(0, 8, B),), found)
    assert result == ("a xy b", (Mark(0, 6, B), Mark(2, 4, M)))


def test_code_is_never_converted() -> None:
    text = "`$x$`"
    found = typed_formula(text, 3)
    assert found is not None
    assert apply_typed(text, (Mark(1, 4, C),), found) is None


# The import's stretches


def _spans(words: list[tuple[str, str]], extra: frozenset[str] = frozenset()) -> list[str]:
    """Formula stretches of a line made of ``(text, font)`` words, one space between."""
    texts, fonts, spaces = [], [], []
    for index, (word, font) in enumerate(words):
        for k, char in enumerate(word):
            texts.append(char)
            fonts.append(font)
            spaces.append(index > 0 and k == 0)
    line = " ".join(w for w, _ in words)
    return [line[a:b] for a, b in formula_spans(texts, fonts, spaces, extra)]


def test_a_stretch_covers_whole_maths_runs_and_the_spaces_inside_only() -> None:
    words = [("so", "CMR10"), ("x", "CMMI10"), ("+", "CMSY10"), ("y", "CMMI10"), ("is", "CMR10")]
    assert _spans(words) == ["x + y"]


def test_letters_and_numbers_beside_a_spaced_sign_join_the_formula() -> None:
    line = [("so", "Arial"), ("y", "Arial-Italic"), ("=", "CMSY10"), ("2", "Arial")]
    assert _spans([*line, ("+", "CMSY10"), ("x", "CMMI10")]) == ["y = 2 + x"]
    # A word beside the sign is a word.
    assert _spans([("mass", "Arial-Italic"), ("=", "CMSY10"), ("m", "CMMI10")]) == ["= m"]


def test_a_lone_digit_or_punctuation_in_a_maths_font_is_left_out() -> None:
    assert _spans([("see", "Calibri"), ("2", "CMMI10"), ("and", "Calibri"), (",", "CMSY10")]) == []
    assert _spans([("page", "Calibri"), ("x", "CambriaMath")]) == ["x"]


def test_italic_letters_and_scripts_touching_maths_join_it() -> None:
    times = "NimbusRomNo9L-ReguItal"
    words = [("f", times), ("(", "CMR10"), ("x", times), (")", "CMR10"), ("=", "CMR10")]
    texts = [w for w, _ in words]
    fonts = [f for _, f in words]
    spans = formula_spans(texts, fonts, [False] * 5, frozenset({"CMR10"}))
    assert spans == ((0, 5),)
    script = formula_spans(
        ["s", "o", "x", "²"], ["Arial", "Arial", "CMMI10", "CMR7"], [False, False, True, False]
    )
    assert script == ((3, 5),)  # "x²" in "so x²"
    # An italic word on its own is emphasis, not maths.
    assert _spans([("very", times), ("big", "NimbusRomNo9L-Regu")]) == []


def test_computer_modern_roman_is_maths_only_beside_another_body_font() -> None:
    assert document_maths_fonts(["Times"] * 50 + ["CMR10"] * 3) == frozenset({"CMR10"})
    assert document_maths_fonts(["CMR10"] * 50 + ["CMMI10"] * 3) == frozenset()
    assert document_maths_fonts([]) == frozenset()


def test_monospace_maths_named_fonts_are_code() -> None:
    assert _spans([("x", "LMMono10-Math")]) == []
