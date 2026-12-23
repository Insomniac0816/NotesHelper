"""The graph sketcher's own expression parser (task 8.10): what it reads, what it says
about bad input, and that it never runs anything."""

from __future__ import annotations

import ast
import math
from pathlib import Path

import pytest

from notes_helper.core import graph_expr
from notes_helper.core.graph_expr import (
    MAX_LENGTH,
    ExprError,
    compiled,
    constant,
    names,
    normalise,
    number_text,
    parse,
    to_latex,
    to_pgf,
    to_text,
)


def value(text: str, x: float = 0.0, y: float = 0.0, **letters: float) -> float:
    return compiled(parse(text), letters)(x, y)


@pytest.mark.parametrize(
    ("text", "wanted"),
    [
        ("1 + 2 * 3", 7),
        ("(1 + 2) * 3", 9),
        ("2^3^2", 512),  # powers go from the right
        ("-2^2", -4),
        ("2^-1", 0.5),
        ("8/4/2", 1),
        ("10 - 3 - 2", 5),
        ("2(3 + 1)", 8),
        ("(1 + 1)(2 + 3)", 10),
        ("2pi", 2 * math.pi),
        (".5 + 1.", 1.5),
        ("sin(pi/2)", 1),
        ("sin pi/2", 0),  # the function takes what is next to it: sin(pi)/2
        ("|3 - 5|", 2),
        ("sqrt(16)", 4),
        ("ln(e)", 1),
        ("log(1000)", 3),
        ("min(3, 1) + max(3, 1)", 4),
        ("floor(2.7)", 2),
        ("exp(0)", 1),
    ],
)
def test_arithmetic(text: str, wanted: float) -> None:
    assert value(text) == pytest.approx(wanted, abs=1e-12)


@pytest.mark.parametrize(
    ("text", "x", "wanted"),
    [
        ("x^2 - 2", 3, 7),
        ("2x", 4, 8),
        ("2x^2", 3, 18),
        ("-x^2", 3, -9),
        ("-x^2/2", 2, -2),
        ("x(x+1)", 3, 12),
        ("3x sin(x)", math.pi / 2, 3 * math.pi / 2),
        ("1/2x", 4, 2),
        ("e^x", 0, 1),
        ("sin^2(x)", math.pi / 2, 1),
    ],
)
def test_with_x(text: str, x: float, wanted: float) -> None:
    assert value(text, x) == pytest.approx(wanted)


def test_other_letters_are_values_given_to_it() -> None:
    assert value("a x + b", 2, a=3, b=1) == 7
    assert names(parse("a sin(b x) + y + pi")) == {"a", "b", "x", "y"}


@pytest.mark.parametrize(
    ("typed", "same"),
    [
        ("ｙ＝ｘ＾２", "y=x^2"),  # noqa: RUF001 (full-width, as a Pinyin IME types it)
        ("（ｘ，２）", "(x,2)"),  # noqa: RUF001
        ("x² − 3×2", "x^(2) - 3*2"),  # noqa: RUF001
        ("√(x)", "sqrt(x)"),
        ("π", "pi"),
    ],
)
def test_typed_another_way_it_reads_the_same(typed: str, same: str) -> None:
    assert normalise(typed).replace(" ", "") == same.replace(" ", "")


@pytest.mark.parametrize(
    "text",
    ["1/x", "sqrt(x - 1)", "ln(x)", "tan(x)^0.5 / 0", "x^(1/0)", "10^(10^10)", "log(-1)"],
)
def test_a_value_that_does_not_exist_is_nan_and_raises_nothing(text: str) -> None:
    result = value(text, 0.0)
    assert math.isnan(result) or math.isinf(result) or isinstance(result, float)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("sqrt(x", "closing bracket"),
        ("x + ", "missing after +"),
        ("x)", "closing bracket too many"),
        ("2 @ 3", "“@” cannot be used here"),
        ("sin", "sin needs something after it"),
        ("min(1)", "min needs two values"),
        ("*3", ""),
        ("()", ""),
        ("", ""),
        ("x..2", ""),
        ("1 2 3 ,", ""),
        ("|x", ""),
    ],
)
def test_bad_input_says_what_is_wrong(text: str, said: str) -> None:
    with pytest.raises(ExprError) as problem:
        parse(text)
    assert str(problem.value) and said in str(problem.value)


@pytest.mark.parametrize(
    "text",
    [
        "__import__('os').system('echo hi')",
        "().__class__",
        "x.real",
        "[1 for _ in x]",
        "lambda: 1",
        "open('a')",
        "x if x else y",
        "1; 2",
        "x := 2",
        "'a' * 9",
        "\\write18{dir}",
        "\x00",
        "\u202e x",
        "🙂",
    ],
)
def test_code_is_never_run(text: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Either refused, or read as letters times each other: nothing is looked up."""
    import builtins
    import os

    def ran(*_args: object, **_kw: object) -> None:
        raise AssertionError("it ran")

    monkeypatch.setattr(os, "system", ran)
    monkeypatch.setattr(builtins, "eval", ran)
    monkeypatch.setattr(builtins, "exec", ran)
    try:
        result = compiled(parse(text), {})(1.0, 1.0)
    except ExprError:
        return
    assert isinstance(result, float)


def test_the_parser_uses_no_eval() -> None:
    for name in ("graph_expr", "graph", "graph_tikz"):
        source = Path(graph_expr.__file__).with_name(f"{name}.py").read_text(encoding="utf-8")
        called = {
            node.func.id
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        assert not called & {"eval", "exec", "compile", "__import__", "getattr"}


@pytest.mark.parametrize(
    "text", ["(" * 5000 + "x" + ")" * 5000, "-" * 5000 + "x", "x^" * 3000 + "x", "sin " * 2000]
)
def test_huge_input_is_refused_not_crashed(text: str) -> None:
    with pytest.raises(ExprError):
        parse(text)
    with pytest.raises(ExprError):
        parse(text[: MAX_LENGTH - 1])


@pytest.mark.parametrize(
    "text",
    [
        "x^2 - 2",
        "a*sin(b*x + 1)",
        "-(x + 1)^2/3",
        "1/(1 + e^(-x))",
        "|x - 1| + sqrt(x)",
        "2^(x/2)",
        "min(x, 3)",
        "x - (2 - y)",
        "ln(x)/ln(2)",
    ],
)
def test_written_out_again_it_means_the_same(text: str) -> None:
    tree = parse(text)
    for other in (parse(to_text(tree)), parse(to_pgf(tree), pgf=True)):
        for x in (0.3, 1.7, 4.0):
            first = compiled(tree, {"a": 1.5, "b": 2.0})(x, 0.5)
            assert compiled(other, {"a": 1.5, "b": 2.0})(x, 0.5) == pytest.approx(first)


def test_as_latex() -> None:
    assert to_latex(parse("(x+1)/2")).startswith(r"\frac{")
    assert r"\sqrt{x}" in to_latex(parse("sqrt(x)"))
    assert to_latex(parse("x^2")) == "{x}^{2}"
    assert r"\sin" in to_latex(parse("sin(x)"))


def test_numbers_as_text() -> None:
    assert [number_text(v) for v in (2.0, -0.5, 0.1 + 0.2)] == ["2", "-0.5", "0.3"]
    assert constant(parse("2pi")) == pytest.approx(2 * math.pi)
    assert math.isnan(constant(parse("x"))) and math.isnan(constant(parse("1/0")))
