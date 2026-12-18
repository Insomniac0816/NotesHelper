"""Finding display equations with made-up characters (importer/maths.py, task 7.3)."""

from __future__ import annotations

from notes_helper.importer.maths import (
    MathsChar,
    MathsLine,
    find_regions,
    is_maths_char,
    is_prose,
)

TEXT, ITALIC, SYMBOLS, LARGE = "CMR10", "CMMI10", "CMSY10", "CMEX10"


def line(
    text: str, x0: float, top: float, x1: float, bottom: float, size: float = 10, font: str = TEXT
) -> MathsLine:
    """A line whose letters are in ``font`` (maths italic letters for ``ITALIC``) and whose
    other characters are in ``TEXT``, the way TeX sets them."""
    chars = []
    space = False
    for ch in text:
        if ch == " ":
            space = True
            continue
        char_font = font if ch.isalpha() or font != ITALIC else TEXT
        chars.append(MathsChar(ch, char_font, space))
        space = False
    return MathsLine(text=text, box=(x0, top, x1, bottom), size=size, chars=tuple(chars))


def captions(lines: list[MathsLine]) -> list[str]:
    return [region.caption(lines) for region in find_regions(lines)]


PROSE_ABOVE = line("We now compute the limit of the function below.", 72, 100, 540, 110)
PROSE_BELOW = line("which is what the theorem says about such limits.", 72, 160, 540, 170)


def test_a_fraction_is_an_equation() -> None:
    lines = [
        PROSE_ABOVE,
        line("y =", 250, 129, 270, 139, font=ITALIC),
        line("a+b", 275, 121, 300, 131, font=ITALIC),
        line("c", 284, 135, 291, 145, font=ITALIC),
        PROSE_BELOW,
    ]
    regions = find_regions(lines)
    assert len(regions) == 1
    assert regions[0].lines == (1, 2, 3)
    assert regions[0].box == (250, 121, 300, 145)
    assert regions[0].caption(lines) == "y = a+b c"


def test_an_integral_with_limits_is_an_equation() -> None:
    lines = [
        PROSE_ABOVE,
        line("\u222b", 250, 118, 260, 146, size=14, font=LARGE),  # a tall ∫
        line("1", 261, 116, 265, 123, size=7),
        line("0", 258, 141, 262, 148, size=7),
        line("x\u00b2 dx = 1/3", 266, 127, 320, 137, font=ITALIC),
        PROSE_BELOW,
    ]
    # Stacked pieces read top to bottom: the upper limit sits higher than the ∫.
    assert captions(lines) == ["1 \u222b 0 x\u00b2 dx = 1/3"]


def test_a_limit_under_lim_is_an_equation() -> None:
    lines = [
        PROSE_ABOVE,
        line("lim", 250, 128, 264, 137),
        line("x\u21922", 249, 136, 266, 143, size=7, font=ITALIC),
        line("f(x) = L", 268, 127, 310, 137, font=ITALIC),
        PROSE_BELOW,
    ]
    assert captions(lines) == ["lim x\u21922 f(x) = L"]


def test_a_matrix_in_brackets_is_an_equation() -> None:
    lines = [
        PROSE_ABOVE,
        line("A =", 230, 129, 250, 139, font=ITALIC),
        line("(", 253, 119, 258, 149, size=20, font=LARGE),
        line("a   b", 262, 121, 290, 131, font=ITALIC),
        line("c   d", 262, 136, 290, 146, font=ITALIC),
        line(")", 293, 119, 298, 149, size=20, font=LARGE),
        PROSE_BELOW,
    ]
    assert captions(lines) == ["A = ( a b c d )"]


def test_a_reaction_with_a_condition_over_its_arrow_is_an_equation() -> None:
    lines = [
        PROSE_ABOVE,
        line("2H\u2082 + O\u2082 \u2192 2H\u2082O", 200, 129, 330, 141, size=11),
        line("\u0394", 262, 122, 270, 130, size=8),  # Δ (heat) over the arrow
        PROSE_BELOW,
    ]
    assert captions(lines) == ["\u0394 2H\u2082 + O\u2082 \u2192 2H\u2082O"]


def test_a_sentence_with_a_greek_letter_stays_text() -> None:
    lines = [
        PROSE_ABOVE,
        line("The angle \u03b8 between the two vectors is small.", 72, 125, 300, 135),
        PROSE_BELOW,
    ]
    assert find_regions(lines) == []


def test_a_fraction_inside_a_sentence_stays_text() -> None:
    lines = [
        line("Halving it, the share is", 72, 128, 180, 138),
        line("1", 182, 121, 187, 130),
        line("2", 182, 135, 187, 144),
        line("of the total, as the next line shows.", 189, 128, 360, 138),
    ]
    assert find_regions(lines) == []


def test_rows_one_under_another_without_stacking_stay_text() -> None:
    lines = [
        PROSE_ABOVE,
        line("x + y = 3", 250, 121, 300, 131, font=ITALIC),
        line("x \u2212 y = 1", 250, 134, 300, 144, font=ITALIC),
        PROSE_BELOW,
    ]
    assert find_regions(lines) == []


def test_numbers_stacked_with_no_maths_stay_text() -> None:
    lines = [
        line("12", 250, 121, 262, 131),
        line("3", 280, 128, 286, 138),
        line("4", 250, 135, 262, 145),
    ]
    assert find_regions(lines) == []


def test_an_equation_number_on_the_row_joins_the_equation() -> None:
    lines = [
        PROSE_ABOVE,
        line("y =", 250, 129, 270, 139, font=ITALIC),
        line("a+b", 275, 121, 300, 131, font=ITALIC),
        line("c", 284, 135, 291, 145, font=ITALIC),
        line("(1.2)", 510, 129, 530, 139),
        PROSE_BELOW,
    ]
    assert captions(lines) == ["y = a+b c (1.2)"]


def test_a_bullet_point_is_prose_even_when_it_is_mostly_maths() -> None:
    point = line("\u2013 |a| \u2265 1, b < 0", 92, 129, 175, 139, font=ITALIC)
    assert is_prose(point)


def test_operator_names_and_maths_letters_are_not_prose() -> None:
    assert not is_prose(line("sin x + cos x = lim f(x)", 200, 100, 320, 110, font=ITALIC))
    assert is_prose(line("the limit exists here", 200, 100, 320, 110))
    # TeX sets no spaces: words running into maths letters still count as words.
    run = MathsLine(
        text="valuesofxonehas",
        box=(0, 0, 100, 10),
        size=10,
        chars=tuple(MathsChar(c, ITALIC if c == "x" else TEXT) for c in "valuesofxonehas"),
    )
    assert is_prose(run)


def test_code_is_never_maths() -> None:
    assert is_prose(line("x = y + 1", 0, 0, 50, 10, font="Consolas"))


def test_maths_characters() -> None:
    assert is_maths_char(MathsChar("x", "CMMI10"))
    assert is_maths_char(MathsChar("x", "ABCDEF+CambriaMath"))
    assert is_maths_char(MathsChar("\u03c3", "Arial"))  # sigma
    assert is_maths_char(MathsChar("\u222b", "Arial"))  # ∫
    assert not is_maths_char(MathsChar("x", "Arial"))


def test_maths_letters_in_a_caption_become_plain_letters() -> None:
    lines = [
        line("\U0001d446\U0001d452\U0001d461 =", 250, 129, 280, 139, font="CambriaMath"),
        line("64", 285, 121, 300, 131, font="CambriaMath"),
        line("2", 288, 135, 296, 145, font="CambriaMath"),
    ]
    assert captions(lines) == ["Set = 64 2"]


def test_a_table_with_maths_in_its_cells_is_not_a_fraction() -> None:
    names = ["S(t)", "V(t)", "R(t)", "Q(t)"]
    units = ["m", "m\u00b2", "m/s", "m\u00b2/s"]
    lines = [PROSE_ABOVE]
    for row, (name, unit) in enumerate(zip(names, units, strict=True)):
        top = 121 + 11 * row
        lines.append(line(name, 72, top, 90, top + 9, font=ITALIC))
        lines.append(line(unit, 108, top + 1, 108 + 6 * len(unit), top + 10))
    lines.append(PROSE_BELOW)
    assert find_regions(lines) == []


def test_the_wrapped_end_of_a_sentence_stays_out_of_the_equation_under_it() -> None:
    lines = [
        line(
            "Here 0 < a < 1, and b is less than ln(1\u2212r)\u00b2 or b is more than",
            92,
            100,
            300,
            110,
        ),
        line("ln(1+r)\u00b2, where", 92, 110, 170, 120, font=ITALIC),  # wraps at line spacing
        line("r =", 140, 129, 155, 139, font=ITALIC),
        line("1 \u00b1 \u221a(1\u2212a\u00b2)", 160, 121, 205, 131, font=ITALIC),
        line("a", 180, 135, 186, 145, font=ITALIC),
        PROSE_BELOW,
    ]
    assert captions(lines) == ["r = 1 \u00b1 \u221a(1\u2212a\u00b2) a"]
