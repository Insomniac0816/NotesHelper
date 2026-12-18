"""The symbol table, its search and typed LaTeX names (task 7.22). No Qt."""

# ruff: noqa: RUF001

from __future__ import annotations

import pytest

from notes_helper.core.symbols import (
    BY_CHAR,
    BY_LATEX,
    RECENT_MAX,
    SYMBOLS,
    Group,
    ends_name,
    in_group,
    read_recent,
    search,
    typed_name,
    with_recent,
)


def test_every_symbol_is_one_code_point_listed_once() -> None:
    chars = [symbol.char for symbol in SYMBOLS]
    assert all(len(char) == 1 for char in chars)
    assert len(set(chars)) == len(chars)
    latex = [name for symbol in SYMBOLS for name in symbol.latex]
    assert len(set(latex)) == len(latex)  # one symbol per LaTeX name
    assert all(name.isascii() and name.isalpha() for name in latex)


def test_the_task_s_symbols_are_all_there() -> None:
    for char in "σΔ∑∫√±≤≠∞→⇌°′ℏÅ":
        assert char in BY_CHAR, char
    for group in Group:
        assert in_group(group)
    assert {s.char for s in in_group(Group.GREEK)} >= set("αβγΓΔΩω")


@pytest.mark.parametrize(
    ("name", "char"),
    [
        ("sigma", "σ"),
        ("Delta", "Δ"),
        ("int", "∫"),
        ("pm", "±"),
        ("to", "→"),
        ("rightarrow", "→"),
        ("leq", "≤"),
        ("le", "≤"),
        ("neq", "≠"),
        ("infty", "∞"),
        ("sum", "∑"),
        ("sqrt", "√"),
        ("rightleftharpoons", "⇌"),
        ("hbar", "ℏ"),
        ("epsilon", "ϵ"),  # as in LaTeX
        ("varepsilon", "ε"),
    ],
)
def test_latex_names(name: str, char: str) -> None:
    assert BY_LATEX[name].char == char


def test_search_by_name() -> None:
    assert search("sigma")[0].char == "σ"
    assert {s.char for s in search("sigma")} >= {"σ", "ς", "Σ", "∑"}
    assert search("Sigma")[0].char == "Σ"  # the exact LaTeX name first
    assert [s.char for s in search("integral")] == ["∫", "∬", "∭", "∮"]
    arrows = search("arrow")
    assert "→" in {s.char for s in arrows} and "⇌" in {s.char for s in arrows}
    assert all(s.group is Group.ARROWS for s in arrows)
    assert search("\\leq")[0].char == "≤"
    assert search("less equal")[0].char == "≤"
    assert search("∞")[0].char == "∞"
    assert search("zzz") == ()
    assert search("  ") == SYMBOLS


def test_ends_name() -> None:
    for char in " .,;:!?)]}=+-\\":
        assert ends_name(char), char
    for char in "a7":  # a letter goes on with the name; digits do not end it either
        assert not ends_name(char)
    assert not ends_name("")
    assert not ends_name("ab")


def test_typed_name_finds_the_name_before_the_typed_character() -> None:
    text = "x = \\sigma "
    found = typed_name(text, len(text) - 1)
    assert found is not None and found.symbol.char == "σ"
    assert text[found.start : found.end] == "\\sigma"
    assert typed_name("\\alpha\\", 6) is not None  # one name ends where the next starts
    delta = typed_name("\\Delta.", 6)
    assert delta is not None and delta.symbol.char == "Δ"


@pytest.mark.parametrize(
    ("text", "end"),
    [
        ("\\sigmax ", 7),  # not a name
        ("sigma ", 5),  # no backslash
        ("\\\\sigma ", 7),  # a doubled backslash
        ("\\ ", 1),  # nothing after the backslash
        ("\\SIGMA ", 6),  # names keep their case
    ],
)
def test_typed_name_leaves_the_rest(text: str, end: int) -> None:
    assert typed_name(text, end) is None


def test_recent_symbols() -> None:
    assert with_recent(("α", "β"), "β") == ("β", "α")
    assert with_recent((), "σ") == ("σ",)
    full = tuple(s.char for s in SYMBOLS[:RECENT_MAX])
    assert len(with_recent(full, "∫")) == RECENT_MAX
    assert with_recent(full, "∫")[0] == "∫"
    assert read_recent("σxσ→") == ("σ", "→")  # unknown characters and repeats go
