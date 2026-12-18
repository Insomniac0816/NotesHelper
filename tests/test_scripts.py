"""Subscripts and superscripts (importer/scripts.py, and its use in extract.py), task 7.2."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from notes_helper.importer.extract import extract
from notes_helper.importer.scripts import Glyph, attach_point, find, render
from pdf_builder import PageSpec, build_pdf

SIZE = 10.0  # the main text
SMALL = 7.0  # scripts
BASE = 100.0  # the main baseline (grows downwards)
RAISE = 0.37 * SIZE  # a superscript, as in TeX and Word
DROP = 0.15 * SIZE  # a subscript


def _line(spec: str, x: float = 0.0, baseline: float = BASE) -> list[Glyph]:
    """Glyphs from a little notation: a character after "^" is a superscript, after "_" a
    subscript; "|" before one starts it where the previous glyph started (stacked on it).
    Letters are 0.6 em wide."""
    glyphs: list[Glyph] = []
    shift, stack = 0.0, False
    size = SIZE
    for ch in spec:
        if ch in "^_":
            shift, size = (-RAISE if ch == "^" else DROP), SMALL
            continue
        if ch == "|":
            stack = True
            continue
        left = glyphs[-1].left if stack and glyphs else x
        glyph = Glyph(ch, left, left + 0.6 * size, baseline + shift, size)
        glyphs.append(glyph)
        x = max(x, glyph.right)
        shift, stack, size = 0.0, False, SIZE
    return glyphs


def _text(glyphs: Sequence[Glyph], others: Sequence[Glyph] = ()) -> str:
    return "".join(render([g.text for g in glyphs], find(glyphs, others)))


# --- The detector, with made-up character boxes -----------------------------------------


def test_water_gets_its_subscript() -> None:
    assert _text(_line("H_2O")) == "H₂O"


def test_sulfate_ion_side_by_side_and_stacked() -> None:
    assert _text(_line("SO_4^2^-")) == "SO₄²⁻"
    assert _text(_line("SO_4|^2^-")) == "SO₄²⁻"  # the 2 starts where the 4 does


def test_powers_and_charges() -> None:
    assert _text(_line("x^2 + y^2")) == "x² + y²"
    assert _text(_line("e^-")) == "e⁻"
    assert _text(_line("10^-^3")) == "10⁻³"
    assert _text(_line("Mg^2^+")) == "Mg²⁺"
    assert _text(_line("x^n")) == "xⁿ"


def test_a_line_with_no_scripts_is_unchanged() -> None:
    line = _line("Water boils at 100 C")
    assert find(line) == [0] * len(line)
    assert _text(line) == "Water boils at 100 C"


def test_a_raised_marker_at_the_start_of_a_line_is_not_a_superscript() -> None:
    assert _text(_line("^1 See the appendix")) == "1 See the appendix"
    assert _text(_line("^1^2 Footnote")) == "12 Footnote"


def test_size_alone_or_shift_alone_is_not_a_script() -> None:
    # A smaller word on the main baseline (a footnote marker set small, not raised).
    small = [
        *_line("Note "),
        *(Glyph(c, 30 + 4 * i, 34 + 4 * i, BASE, SMALL) for i, c in enumerate("12")),
    ]
    assert find(small) == [0] * len(small)
    # A raised character as large as the main text (another font, a big symbol).
    big = [*_line("a"), Glyph("2", 6, 12, BASE - RAISE, SIZE)]
    assert find(big) == [0, 0]
    # Shifted too far to belong to the line.
    far = [*_line("a"), Glyph("2", 6, 10, BASE - 1.2 * SIZE, SMALL)]
    assert find(far) == [0, 0]


def test_words_after_a_symbol_on_another_baseline_are_not_scripts() -> None:
    # A large "✗" bullet sits lower than the smaller sentence after it, which is raised
    # and small against it; but a run with word spaces in it is text, not a script.
    cross = Glyph("✗", 0, 14, BASE + 2, 14.0)
    words = [
        Glyph(ch, 16 + 6 * i, 21 + 6 * i, BASE, 11.5, space_before=i in (5, 9))
        for i, ch in enumerate("Tokyogoesoffline")
    ]
    assert find([cross, *words]) == [0] * (1 + len(words))
    # The same two letters without a space are a superscript of the symbol.
    assert find([cross, *words[:2]]) == [0, 1, 1]


def test_a_run_without_unicode_forms_stays_as_it_is() -> None:
    line = _line("e^2^x")
    assert find(line) == [0, 1, 1]  # a superscript run ...
    assert _text(line) == "e2x"  # ... but "x" has no form, so none of it changes
    assert _text(_line("A_R")) == "AR"
    assert _text(_line("x_n")) == "xn"  # no subscript n in Unicode


def test_minus_signs_and_brackets_convert() -> None:
    assert _text(_line("X^(^n^)^+")) == "X⁽ⁿ⁾⁺"
    assert _text(_line("x_(_1_)")) == "x₍₁₎"
    line = _line("a^2")
    line[-1:] = [Glyph("\u2212", line[-1].left, line[-1].right, BASE - RAISE, SMALL)]
    assert _text(line) == "a⁻"


def test_a_fraction_stacked_in_the_line_is_not_a_script() -> None:
    # "= ½": centred over each other and set apart from the "=" by a space.
    line = _line("= ")
    line += [
        Glyph("1", 12.0, 16.2, BASE - 0.39 * SIZE, SMALL),
        Glyph("2", 12.0, 16.2, BASE + 0.34 * SIZE, SMALL),
    ]
    assert find(line) == [0, 0, 0, 0]


def test_a_fraction_split_over_two_lines_is_not_a_script() -> None:
    line = _line("amu = 1")
    line[-1] = Glyph("1", line[-1].left, line[-1].left + 4.2, BASE - 0.39 * SIZE, SMALL)
    denominator = _line("12 of the mass", x=line[-1].left - 2)
    denominator[:2] = [
        Glyph(g.text, g.left, g.left + 4.2, BASE + 0.34 * SIZE, SMALL) for g in denominator[:2]
    ]
    assert _text(line) == "amu = ¹"  # alone, the numerator looks like a superscript
    assert _text(line, others=denominator) == "amu = 1"


def test_a_superscript_on_a_denominator_counts_from_the_denominator() -> None:
    # "2²" sitting lower than the line's "=" (the bottom of a fraction): still a square.
    line = [
        *_line("2^2", baseline=BASE + 0.4 * SIZE),
        *_line(" = 2^1^4", x=12),
    ]
    assert _text(line) == "2² = 2¹⁴"


# --- Putting a split-off script back -----------------------------------------------------


def test_a_stacked_subscript_split_off_goes_back_after_its_partner() -> None:
    line = _line("b = a^2 and")
    two = next(i for i, g in enumerate(line) if g.text == "2")
    stray = [Glyph("0", line[two].left, line[two].left + 4.2, BASE + 0.25 * SIZE, SMALL)]
    assert attach_point(line, stray) == two + 1


def test_a_split_off_script_with_the_line_going_on_goes_at_the_end() -> None:
    line = _line("lying in F^x")
    x = line[-1]
    stray = [Glyph("p", x.left, x.left + 4.2, BASE + 0.25 * SIZE, SMALL), *_line(" c F", x.right)]
    assert attach_point(line, stray) == len(line)
    # Not if what follows is not on the line's baseline.
    lower = [stray[0], *_line(" c F", x.right, baseline=BASE + 5)]
    assert attach_point(line, lower) is None


def test_a_fraction_denominator_is_not_put_back() -> None:
    line = _line("x < -")
    numerator = Glyph("1", line[-1].right, line[-1].right + 4.2, BASE - 0.39 * SIZE, SMALL)
    line.append(numerator)
    # Under the numerator, but too deep for a subscript.
    deep = [Glyph("2", numerator.left, numerator.right, BASE + 0.34 * SIZE, SMALL)]
    assert attach_point(line, deep) is None
    # The numerator of a fraction whose denominator is in another piece.
    line.pop()
    assert attach_point(line, [numerator], others=deep) is None


def test_main_text_is_not_put_back_as_a_script() -> None:
    line = _line("Heading")
    assert attach_point(line, _line("Body text", baseline=BASE + 14)) is None
    # A small piece right under the main text, not under a script.
    under = [Glyph("2", line[1].left, line[1].right, BASE + DROP, SMALL)]
    assert attach_point(line, under) is None


# --- In real PDFs -------------------------------------------------------------------------


def _scripted(page: PageSpec, x: float, top: float, parts: Sequence[tuple[str, str]]) -> None:
    """Draw ``parts`` (text, "" / "^" / "_") one after another at 12 pt, scripts at 8 pt,
    with Helvetica's widths."""
    widths = {"H": 0.722, "O": 0.778, "S": 0.667, "x": 0.5, "e": 0.556, " ": 0.278}
    for text, kind in parts:
        size = 12.0 if not kind else 8.0
        # The builder puts the baseline 0.72 em below ``top``: keep the main one at
        # ``top + 8.64`` and move scripts from there.
        baseline = top + 8.64 + {"": 0.0, "^": -0.35 * 12, "_": 0.15 * 12}[kind]
        page.text(text, x, baseline - 0.72 * size, size)
        x += sum(widths.get(c, 0.556) for c in text) * size


def test_extracted_lines_hold_unicode_scripts(tmp_path: Path) -> None:
    page = PageSpec()
    _scripted(page, 50, 100, [("H", ""), ("2", "_"), ("O", "")])
    _scripted(page, 50, 140, [("SO", ""), ("4", "_"), ("2-", "^")])
    _scripted(page, 50, 180, [("x", ""), ("2", "^"), (" grows", "")])
    _scripted(page, 50, 220, [("1", "^"), ("Footnote", "")])
    result = extract(build_pdf(tmp_path / "scripts.pdf", [page]), None)
    assert [line.text for line in result.lines] == ["H₂O", "SO₄²⁻", "x² grows", "1Footnote"]
    assert all(line.size == 12 for line in result.lines)
