"""The line of best fit, pasted columns and the normal curve of the graph sketcher (task
9.24): the numbers, what is said when there is none, storing them and LaTeX. No window."""

# ruff: noqa: RUF001

from __future__ import annotations

import math
import random
import time
from dataclasses import replace

import pytest

from notes_helper.core import clipboard
from notes_helper.core.graph import (
    MAX_LINES,
    MAX_POINTS,
    FitLabel,
    Graph,
    GraphLine,
    LineKind,
    LineStyle,
    Shade,
    ShadeValue,
    View,
    draw,
    fit_of,
    read_graph,
    read_line,
)
from notes_helper.core.graph_chance import PRESETS, with_distribution
from notes_helper.core.graph_fit import best_fit, equation, r_squared, text
from notes_helper.core.graph_paste import Columns, read_columns, with_columns
from notes_helper.core.graph_shade import description, notes, value_label
from notes_helper.core.graph_tikz import from_tikz, to_tikz
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.table import Table
from notes_helper.core.tree import Tree

R2 = FitLabel.R_SQUARED
LAB = "(1, 2.3), (2, 3.6), (3, 6.4), (4, 7.7), (5, 10.4), (6, 11.8), (7, 14.3), (8, 15.6)"


def note(graph: Graph) -> str:
    return notes(graph, read_graph(graph)).get(0, "")


def said(*points: tuple[float, float]) -> tuple[str, str]:
    fit = best_fit(points)
    return text(equation(fit)), text(r_squared(fit))


# The line


ANSCOMBE_X = (10, 8, 13, 9, 11, 14, 6, 4, 12, 7, 5)


@pytest.mark.parametrize(
    ("xs", "ys", "slope", "start", "r2"),
    [  # Anscombe's quartet, as published
        (
            ANSCOMBE_X,
            (8.04, 6.95, 7.58, 8.81, 8.33, 9.96, 7.24, 4.26, 10.84, 4.82, 5.68),
            0.500091,
            3.000091,
            0.666542,
        ),
        (
            ANSCOMBE_X,
            (9.14, 8.14, 8.74, 8.77, 9.26, 8.10, 6.13, 3.10, 9.13, 7.26, 4.74),
            0.5,
            3.000909,
            0.666242,
        ),
        (
            ANSCOMBE_X,
            (7.46, 6.77, 12.74, 7.11, 7.81, 8.84, 6.08, 5.39, 8.15, 6.42, 5.73),
            0.499727,
            3.002455,
            0.666324,
        ),
        (
            (8, 8, 8, 8, 8, 8, 8, 19, 8, 8, 8),
            (6.58, 5.76, 7.71, 8.84, 8.47, 7.04, 5.25, 12.50, 5.56, 7.91, 6.89),
            0.499909,
            3.001727,
            0.666707,
        ),
    ],
)
def test_known_lines(
    xs: tuple[float, ...], ys: tuple[float, ...], slope: float, start: float, r2: float
) -> None:
    fit = best_fit(tuple(zip(xs, ys, strict=True)))
    assert (fit.slope, fit.start, fit.r2) == pytest.approx((slope, start, r2), abs=1e-6)


@pytest.mark.parametrize(
    ("points", "line", "squared"),
    [
        (((0, 1), (1, 3), (2, 5)), "y = 2x + 1", "r² = 1"),
        (((1, -1), (2, -2)), "y = −x", "r² = 1"),
        (((-1, 1), (0, 0), (1, 1)), "y ≈ 0.6667", "r² = 0"),
        (((2000, 1), (2001, 2.1), (2002, 2.9)), "y = 0.95x − 1898.95", "r² ≈ 0.9918"),
        (((0, 0), (1, 1), (2, 2.0001)), "y ≈ 1.00005x − 0.00001667", "r² ≈ 0.9999"),
        (((1, 2), (2, 2), (4, 2)), "y = 2", ""),  # r² has no meaning
    ],
)
def test_in_short_numbers(points: tuple[tuple[float, float], ...], line: str, squared: str) -> None:
    """= only for an exact number, and r² is never 1 by rounding."""
    assert said(*points) == (line, squared)


def test_numbers_of_any_size() -> None:
    assert best_fit(((1e200, 1), (2e200, 3), (3e200, 5))).r2 == pytest.approx(1)
    tiny = best_fit(((1e-9, 1e-9), (2e-9, 2e-9), (3e-9, 3e-9)))
    assert (tiny.slope, tiny.r2) == pytest.approx((1, 1))


@pytest.mark.parametrize(
    ("points", "why"),
    [
        ("(1, 2)", "No line of best fit: it needs two or more points"),
        ("(-2, 1), (-2, 5)", "No line of best fit: every point is at x = −2"),
        ("(3, 1), (3, 1)", "No line of best fit: every point is at x = 3"),
        ("(1, 2), (2, 2)", "r² is not defined: every y is the same"),
        ("(1, 2), (2, 3)", ""),
    ],
)
def test_no_false_line_and_why(points: str, why: str) -> None:
    graph = Graph((GraphLine(points, fit=R2),))
    assert note(graph).replace("\u00a0", " ") == why
    (drawn,) = draw(graph, read_graph(graph), View(), 800, 600)
    assert bool(drawn.paths) == (not why.startswith("No line"))
    assert not note(Graph((GraphLine(points),)))


def test_it_follows_its_points_also_by_a_slider() -> None:
    def slope(a: int) -> float:
        graph = Graph((GraphLine("(0, 0), (1, a)", fit=R2), GraphLine(f"a = {a}")))
        read = read_graph(graph)
        fit = fit_of(graph.lines[0], read.lines[0], read.values)
        assert fit is not None
        (path,) = draw(graph, read, View(), 800, 600)[0].paths
        (x0, y0), (x1, y1) = path[0], path[-1]
        assert (y1 - y0) / (x1 - x0) == pytest.approx(fit.slope)
        return fit.slope

    assert slope(2) == 2 and slope(-3) == -3


def test_it_is_hidden_and_waits_with_its_points() -> None:
    line = GraphLine("(0, 0), (1, 1)", fit=R2)
    for other in (replace(line, hidden=True), replace(line, text="y = x"), GraphLine(line.text)):
        read = read_graph(Graph((other,)))
        assert fit_of(other, read.lines[0], read.values) is None


# Storing


def test_a_graph_from_before_is_the_same_and_a_fit_is_kept() -> None:
    old = Graph((GraphLine("(1, 2), (2, 3)"), GraphLine("y = x")))
    assert "fit" not in old.to_json()
    assert Graph.from_json(old.to_json()) == old
    for label in FitLabel:
        new = Graph((replace(old.lines[0], fit=label, style=LineStyle.DASHED), old.lines[1]))
        assert Graph.from_json(new.to_json()) == new
    for damaged in ('"no"', "3", "[]", "{}", "null"):
        source = f'{{"lines": [{{"text": "(1, 2)", "fit": {damaged}}}]}}'
        assert Graph.from_json(source).lines[0].fit is None


def test_what_a_screen_reader_says() -> None:
    graph = Graph((GraphLine(LAB, fit=R2), GraphLine("(1, 2), (2, 3)")))
    assert description(graph) == (
        "Graph of 8 points, best fit y = 1.97x + 0.1464, r squared 0.9944 and (1, 2), (2, 3)"
    )


def test_many_points_are_named_by_the_first_ones() -> None:
    assert read_line(LAB).latex().count("left(") == 2
    assert r"\ldots" in read_line(LAB).latex()
    assert read_line("(1, 2), (3, 4), (5, 6)").latex().count("left(") == 3


# Pasting


SHEET = "Load (N)\tStretch (mm)\r\n1\t2.3\r\n2\t3.6\r\n4\tn/a\r\n\r\n5\t10.4\r\n"


def pasted(source: str, *lines: str, at: int = 0) -> tuple[Graph, int, str]:
    columns = read_columns(source)
    assert columns is not None
    done = with_columns(Graph(tuple(GraphLine(t) for t in lines or ("",))), at, columns)
    return done.graph, done.line, done.note.replace("\u00a0", " ")


def test_two_columns_of_a_spreadsheet() -> None:
    graph, line, said = pasted(SHEET)
    assert (graph.lines[line].text, line) == ("(1, 2.3), (2, 3.6), (5, 10.4)", 0)
    assert said == "3 points added. 2 rows left out: “Load (N)”, “n/a”"


def test_two_columns_of_a_table_in_a_note() -> None:
    rows = (("t", "v"), ("0", "1.5"), ("1\nhour", "2"), ("−2", "1e3"), ("4", ""))
    table = Node(1, 1, None, 0, NodeType.TABLE, Table(rows).to_json(), Style(), None, None)
    copied = clipboard.copy_rows(Tree([table]), [1], lambda _: None)
    assert copied is not None
    columns = read_columns(clipboard.plain_text(copied))
    assert columns == Columns(((0, 1.5), (-2, 1000)), ("t", "1 hour", ""))


def test_a_comma_in_a_number_is_never_guessed() -> None:
    assert pasted("1\t2\n1,5\t3\n2\t1,234\n")[2] == "1 point added. 2 rows left out: “1,5”, “1,234”"
    graph, _, said = pasted("1,5\t2,5\n", "y = x")
    assert graph.lines == (GraphLine("y = x"),)
    assert said == "No points added. 1 row left out: “1,5”"


@pytest.mark.parametrize("source", ["y = x^2", "(1, 2)", "a\tb\nc\td", "1\n2\n3", "", "\t"])
def test_other_text_is_not_columns(source: str) -> None:
    assert read_columns(source) is None


def test_where_the_points_go() -> None:
    two = "1\t2\n3\t4\n"
    graph, line, _ = pasted(two, "(0, 0)", "y = x")
    assert (graph.lines[0].text, line) == ("(0, 0), (1, 2), (3, 4)", 0)
    graph, line, _ = pasted(two, "y = x", "a = 1")
    assert [one.text for one in graph.lines] == ["y = x", "(1, 2), (3, 4)", "a = 1"]
    assert line == 1
    full = ("y = x",) * MAX_LINES
    graph, _, said = pasted(two, *full)
    assert len(graph.lines) == MAX_LINES and said.startswith("Not pasted")


def test_what_is_out_of_sight_is_shown() -> None:
    assert pasted("1\t2\n3\t4\n")[0].view == View()
    view = pasted("60\t2000\n180\t2600\n")[0].view
    assert view.x_min < 0 < 180 < view.x_max  # with the axis that is close by
    assert 0 < view.y_min < 2000 and view.y_max > 2600
    assert pasted("50\t7\n")[0].view.usable()


def test_columns_beside_and_rows_too_many() -> None:
    assert pasted("1\t2\t9\n")[2] == "1 point added. Only the first two columns are used"
    many = "".join(f"{i}\t{i}\n" for i in range(MAX_POINTS + 88))
    graph, _, said = pasted(many)
    assert len(read_line(graph.lines[0].text).points) == MAX_POINTS
    assert said == "200 points added. 88 rows left out: a line has at most 200 points"
    again = pasted("1\t2\n", graph.lines[0].text)
    assert again[0].lines == graph.lines and again[2].startswith("Not pasted")
    assert "at most 200 points" in read_line(graph.lines[0].text + ", (1, 2)").error


def test_as_many_points_as_there_may_be_are_read_and_drawn_in_a_moment() -> None:
    dice = random.Random(924)
    rows = "".join(f"{dice.uniform(-1e5, 1e5)}\t{dice.gauss(0, 1)}\n" for _ in range(MAX_POINTS))
    graph = pasted(rows)[0]
    graph = Graph((replace(graph.lines[0], fit=R2),) * 5, graph.view)
    best = math.inf
    for _ in range(3):
        read_line.cache_clear()
        begun = time.perf_counter()
        draw(graph, read_graph(graph), graph.view, 800, 600)
        best = min(best, time.perf_counter() - begun)
    print(f"five lines of {MAX_POINTS} points: {best * 1000:.1f} ms")
    assert best < 0.1


# The normal curve


def test_its_height() -> None:
    graph = Graph((GraphLine("y = normal(2, 0.5)"),))
    (path,) = draw(graph, read_graph(graph), View(-4, 8, -1, 1), 800, 600)[0].paths
    top = max(path, key=lambda p: p[1])
    assert top == pytest.approx((2, 1 / (0.5 * math.sqrt(2 * math.pi))), abs=1e-9)
    same = read_line("y = 1/(0.5 sqrt(2pi)) e^(-(x-2)^2/(2*0.5^2))")
    assert same.kind is LineKind.CURVE  # the long way still works


@pytest.mark.parametrize(
    ("line", "number"),
    [
        ("y = normal(0, 1) {-1 < x < 1}", "≈ 0.6827"),
        ("y = normal(0, 1) {-2 < x < 2}", "≈ 0.9545"),
        ("y = normal(0, 1) {-1.96 < x < 1.96}", "≈ 0.95"),
        ("y = normal(100, 15) {100 < x < 130}", "≈ 0.4772"),
        ("y = normal(0.3, 0.001) {-5 < x < 5}", "= 1"),  # far too narrow to be come upon
        ("y = normal(0.3, 0.0001) - 0.05 {-5 < x < 5}", "= 0.5"),
    ],
)
def test_known_parts_of_it(line: str, number: str) -> None:
    graph = Graph((GraphLine(line, shade=Shade(None, ShadeValue.INTEGRAL)),))
    assert value_label(graph, read_graph(graph), 0) == ("Integral", number)


def test_a_narrow_one_is_drawn_to_its_top() -> None:
    graph = Graph((GraphLine("y = normal(0.3, 0.001)"),))
    paths = draw(graph, read_graph(graph), View(-50, 50, -10, 500), 800, 600)[0].paths
    assert max(y for path in paths for _, y in path) == pytest.approx(398.94, abs=0.01)


@pytest.mark.parametrize("value", ["0", "-1"])
def test_a_standard_deviation_of_0_or_less_draws_nothing_and_says_why(value: str) -> None:
    shade = Shade(None, ShadeValue.AREA)
    graph = Graph(
        (GraphLine("y = normal(0, k) {-1 < x < 1}", shade=shade), GraphLine(f"k={value}"))
    )
    assert not draw(graph, read_graph(graph), View(), 800, 600)[0].paths
    assert note(graph) == "Not drawn: standard deviation k must be above 0"
    plain = Graph((GraphLine(f"y = normal(0, {value})"),))
    assert note(plain) == "Not drawn: the standard deviation must be above 0"


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("normal", "needs two values"),
        ("normal(1)", "needs two values"),
        ("normal(0, 1, 2)", "needs two values"),
        ("p = normal(0, 1)", "write y = …"),
        ("(1, normal(0, 1))", "not x or y"),
    ],
)
def test_wrongly_typed_it_says_what_is_needed(typed: str, said: str) -> None:
    assert said in read_line(typed).error


def test_adding_one() -> None:
    graph, at = with_distribution(Graph((GraphLine(""),)), PRESETS[0])
    assert [line.text for line in graph.lines] == ["y = normal(m, s)", "m = 0", "s = 1"]
    assert at == 0 and graph.lines[2].low > 0 and not read_graph(graph).errors()
    graph, at = with_distribution(replace(graph, view=View()), PRESETS[0])
    assert at == 3 and graph.lines[3].text == "y = normal(m_1, s_1)"
    assert not read_graph(graph).errors()
    assert graph.lines[3].colour != graph.lines[0].colour
    (path,) = draw(graph, read_graph(graph), graph.view, 800, 600)[0].paths
    assert graph.view.y_min < 0 < max(y for _, y in path) < graph.view.y_max


# LaTeX


GRAPHS = [
    Graph((GraphLine(LAB, fit=label, style=style),))
    for label in FitLabel
    for style in (LineStyle.SOLID, LineStyle.DOTTED)
] + [
    Graph((GraphLine("(1, 2)", "red", fit=R2, style=LineStyle.DASHED), GraphLine("y = x"))),
    Graph((GraphLine("(1, 2), (1, 3)", fit=FitLabel.EQUATION), GraphLine("(5, 5)", "green"))),
    Graph((GraphLine("(1, a), (2, 3)", "yellow", fit=R2), GraphLine("a = 2"))),
    Graph((GraphLine("(1, 2), (2, 3)", hidden=True, fit=FitLabel.NONE),)),
    Graph((GraphLine("(1, 2), (2, 3)", fit=R2), GraphLine("(1, 1), (2, 5)", "red", fit=R2))),
    Graph(
        (
            GraphLine("y = 3normal(m, s) + 1 {m - s < x < m + s}", shade=Shade()),
            GraphLine("m = 0.5"),
            GraphLine("s = 1", low=0.1),
            GraphLine("x^2 + normal(0, 1) = y^2", "red"),
        )
    ),
]


@pytest.mark.parametrize("graph", GRAPHS)
def test_lines_latex_lines_loses_nothing(graph: Graph) -> None:
    source = to_tikz(graph)
    assert from_tikz(source, graph).problems == ()
    assert from_tikz(source, graph).graph == graph
    alone = from_tikz(source).graph  # and with nothing to compare it with

    def looks(one: Graph) -> set[tuple[object, ...]]:
        drawn = [line for line in one.lines if read_line(line.text).drawn()]
        return {(line.colour, line.style, line.fit, line.hidden) for line in drawn}

    assert looks(alone) == looks(graph)


def test_it_is_code_that_pgfplots_draws() -> None:
    graph, _ = with_distribution(Graph((GraphLine("(0, 1), (1, 3), (2, 5)", fit=R2),)), PRESETS[0])
    source = to_tikz(graph)
    assert r"\addplot[blue] {2*x + 1};" in source
    assert "% best fit, label: equation and r^2" in source
    assert r"declare function={normal(\x,\m,\s)=1/(\s*sqrt(2*pi))" in source
    assert "{normal(x,m,s)};" in source and "% line" not in source
    assert "normal(" not in to_tikz(Graph((GraphLine("y = x"),)))


def code(body: str) -> str:
    return "\\begin{tikzpicture}\n\\begin{axis}\n" + body + "\n\\end{axis}\n\\end{tikzpicture}"


POINTS = r"\addplot[blue, only marks] coordinates {(0,0) (1,5)};"


def test_a_point_changed_in_the_code_moves_the_line() -> None:
    read = from_tikz(code(POINTS + "\n\\addplot[blue, dashed] {2*x + 1};\n% best fit"))
    assert not read.problems
    assert read.graph.lines == (
        GraphLine("(0, 0), (1, 5)", fit=R2, style=LineStyle.DASHED),
    )  # worked out from the points, whatever the plot said


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (r"\addplot[blue] {2*x};" + "\n% best fit", "comes right after its points"),
        ("% best fit", "comes right after its points"),
        (r"\addplot[blue] {normal(0,1)};", "needs x and two values"),
    ],
)
def test_code_that_is_not_right_says_so(body: str, said: str) -> None:
    assert said in from_tikz(code(body)).problems[0].message


def test_only_our_formula_may_be_named_normal() -> None:
    source = to_tikz(Graph((GraphLine("y = normal(0, 1)"),)))
    spaced = source.replace("sqrt(2*pi))*", "sqrt(2*pi))\n    * ").replace(r"\m", r"\mean")
    assert not from_tikz(spaced).problems
    other = source.replace("/2);", "/3);")
    assert "another formula" in from_tikz(other).problems[0].message
