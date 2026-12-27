"""The area under a graph (task 9.23): known integrals, when there is no number and why,
what is filled, and a shade kept through storing, removing lines and LaTeX."""

from __future__ import annotations

import json
import math
from itertools import pairwise

import pytest

from notes_helper.core.graph import (
    Graph,
    GraphLine,
    LineStyle,
    Shade,
    ShadeValue,
    View,
    read_graph,
)
from notes_helper.core.graph_shade import Found, description, found, notes, shades, value_label
from notes_helper.core.graph_tikz import Code, from_tikz, to_tikz

AREA, INTEGRAL, NO_VALUE = ShadeValue.AREA, ShadeValue.INTEGRAL, ShadeValue.NONE


def under(text: str, *others: str, to: int | None = None, value: ShadeValue = AREA) -> Graph:
    """A graph with its first line shaded."""
    lines = [GraphLine(text, shade=Shade(to, value)), *map(GraphLine, others)]
    return Graph(tuple(lines))


def measured(graph: Graph) -> Found:
    read = read_graph(graph)
    shade = graph.lines[0].shade
    assert shade is not None
    other = None if shade.to is None else read.lines[shade.to]
    return found(read.lines[0], other, tuple(sorted(read.values.items())))


def label(graph: Graph) -> tuple[str, str] | None:
    return value_label(graph, read_graph(graph), 0)


def note(graph: Graph) -> str:
    return notes(graph, read_graph(graph)).get(0, "")


# The number


@pytest.mark.parametrize(
    ("text", "integral", "area"),
    [
        ("y = x^2 {0 < x < 3}", 9, 9),
        ("y = x^2 {3 > x > 0}", 9, 9),
        ("y = -x^2 {0 <= x <= 3}", -9, 9),
        ("y = sin(x) {0 < x < 2pi}", 0, 4),
        ("y = x^3 {-2 < x < 2}", 0, 8),
        ("y = 0.5x^2 - 4 {-4 < x < -1}", -1.5, 32 * math.sqrt(2) / 3 - 55 / 6),
        ("y = 1/x {1 < x < e}", 1, 1),
        ("y = e^x {0 < x < 1}", math.e - 1, math.e - 1),
        ("y = sqrt(x) {0 < x < 4}", 16 / 3, 16 / 3),
        ("y = sqrt(4 - x^2) {-2 < x < 2}", 2 * math.pi, 2 * math.pi),
        ("y = |x| {-1 < x < 2}", 2.5, 2.5),
        ("y = 1/(1 + x^2) {-1 < x < 1}", math.pi / 2, math.pi / 2),
        ("y = sin(50x) {0 < x < pi}", 0, 2),
        ("y = e^(-1000(x - 0.3)^2) {0 < x < 1}", 0.0560499121640, 0.0560499121640),
        ("y = 5 {-2 < x < 2}{x > 0}", 10, 10),
        ("y = 0 {0 < x < 1}", 0, 0),
    ],
)
def test_known_integrals(text: str, integral: float, area: float) -> None:
    result = measured(under(text))
    assert not result.reason
    assert result.integral == pytest.approx(integral, abs=1e-8)
    assert result.area == pytest.approx(area, abs=1e-8)


@pytest.mark.parametrize(
    ("one", "other", "area"),
    [
        ("y = x + 2 {-1 < x < 2}", "y = x^2", 4.5),
        ("y = x^2", "y = x + 2 {-1 < x < 2}", 4.5),  # the limits of either
        ("y = x {-1 < x < 5}", "y = x^3 {-3 < x < 1}", 0.5),  # where they overlap; they cross
        ("y = sin(x) {0 < x < 2pi}", "y = cos(x)", 4 * math.sqrt(2)),
    ],
)
def test_between_two_curves(one: str, other: str, area: float) -> None:
    assert measured(under(one, other, to=1)).area == pytest.approx(area, abs=1e-8)


def test_a_single_missing_place_is_no_gap() -> None:
    """sin(x)/x has no height at 0, but the area is there: also when 0 is an end."""
    whole = measured(under("y = sin(x)/x {-1 < x < 2}"))
    halves = [measured(under(f"y = sin(x)/x {{{ends}}}")) for ends in ("-1 < x < 0", "0 < x < 2")]
    assert not whole.reason
    assert whole.area == pytest.approx(sum(h.area for h in halves), abs=1e-8)
    assert whole.area == pytest.approx(0.946083070367 + 1.605412976803, abs=1e-8)
    assert measured(under("y = (x^2 - 1)/(x - 1) {0 < x < 2}")).area == pytest.approx(4)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("y = 1/x {-1 < x < 1}", "No area: the curve has a gap at x = 0"),
        ("y = 1/x {-1 < x < 2.017}", "No area: the curve has a gap at x = 0"),
        ("y = 1/(x - 0.3)^2 {0 < x < 1}", "No area: the curve has a gap at x = 0.3"),
        ("y = tan(x) {0 < x < 2}", "No area: the curve has a gap at x = 1.5708"),
        ("y = floor(x) {0.5 < x < 1.7}", "No area: the curve has a gap at x = 1"),
        ("y = sqrt(x^2 - 1) {-2 < x < 2}", "No area: the curve has a gap at x = -1"),
        ("y = 0.001/(x - 0.3) + x^2 {0 < x < 1}", "No area: the curve has a gap at x = 0.3"),
        ("y = 1/x {0 < x < 2}", "No area: the curve never reaches x = 0"),
        ("y = ln(x) {0 < x < 1}", "No area: the curve never reaches x = 0"),
        ("y = 1/(3 - x) {0 < x < 3}", "No area: the curve never reaches x = 3"),
        ("y = sqrt(x) {-1 < x < 2}", "No area: the curve only starts at x = 0"),
        ("y = sqrt(1 - x) {-1 < x < 2}", "No area: the curve ends at x = 1"),
        ("y = ln(x) {-3 < x < -1}", "No area: the curve is not between the limits"),
        ("y = sin(1/x) {-1 < x < 1.3}", "No area: the curve changes too fast to work it out"),
        ("y = x^2 {3 < x < 0}", "No area: nothing is between the limits"),
        ("y = x^2 {0 < x < 3}{y > 1}", "No area: the limits must be numbers for x"),
        ("y = x^2", "No area without limits. Add them, such as {0 < x < 3}"),
        ("y = x^2 {x > 0}", "No area without limits"),
    ],
)
def test_no_number_and_why(text: str, said: str) -> None:
    graph = under(text)
    assert note(graph).startswith(said)
    assert label(graph) is None
    assert not note(under(text, value=NO_VALUE))  # no number wanted: nothing to say


def test_a_gap_in_the_other_curve_counts_too() -> None:
    graph = under("y = x {0 < x < 2}", "y = 1/(x - 1)", to=1)
    assert note(graph) == "No area: the other curve has a gap at x = 1"


@pytest.mark.parametrize(
    ("text", "value", "said"),
    [
        ("y = x^2 {0 < x < 3}", AREA, ("Area", "= 9")),
        ("y = -x^2 {0 < x < 3}", INTEGRAL, ("Integral", "= -9")),
        ("y = -x^2 {0 < x < 3}", AREA, ("Area", "= 9")),
        ("y = sin(x) {0 < x < 2pi}", INTEGRAL, ("Integral", "= 0")),
        ("y = sin(x) + 2 {0 < x < 3}", AREA, ("Area", "≈ 7.99")),
        ("y = 0.001x {0 < x < 0.1}", AREA, ("Area", "= 0.000005")),
        ("y = 1000x {0 < x < 5}", AREA, ("Area", "= 12500")),
        ("y = e^x {0 < x < 20}", AREA, ("Area", "≈ 485165194")),
        ("y = x {0 < x < 1}", NO_VALUE, None),
    ],
)
def test_the_label_says_which_number_and_if_it_is_rounded(
    text: str, value: ShadeValue, said: tuple[str, str] | None
) -> None:
    assert label(under(text, value=value)) == said


def test_it_follows_the_sliders() -> None:
    for b, area in ((2, "= 2"), (4, "= 8"), (-2, None)):
        graph = under("y = x {a < x < b}", "a = 0", f"b = {b}")
        said = label(graph)
        assert (said and said[1]) == area


# What is filled


def filled(graph: Graph, view: View | None = None) -> float:
    """The size of what is painted, from its columns."""
    seen = view or View()
    total = 0.0
    for area in shades(graph, read_graph(graph), seen, 800, 600):
        for part in area.parts:
            for (x0, a0, b0), (x1, a1, b1) in pairwise(part):
                total += (x1 - x0) * (abs(a0 - b0) + abs(a1 - b1)) / 2
    return total


def test_the_shade_is_as_big_as_the_number() -> None:
    wide = View(-10, 10, -15, 15)
    for graph in (
        under("y = x^2 {0 < x < 3}"),
        under("y = sin(x) {0 < x < 2pi}"),
        under("y = x + 2 {-1 < x < 2}", "y = x^2", to=1),
    ):
        assert filled(graph, wide) == pytest.approx(measured(graph).area, rel=2e-3)


def test_straight_sides_are_where_the_limits_cut() -> None:
    def sides(text: str) -> list[float]:
        graph = under(text)
        (area,) = shades(graph, read_graph(graph), View(), 800, 600)
        return [round(x, 6) for x, _, _ in area.sides]

    assert sides("y = x + 5 {-1 < x < 2}") == [-1, 2]
    assert sides("y = sqrt(x) + 1") == []  # where the curve itself starts there is none


def test_a_curve_far_out_of_sight_is_still_filled_to_the_top() -> None:
    graph = under("y = 100 {0 < x < 2}")
    (area,) = shades(graph, read_graph(graph), View(), 800, 600)
    assert all(abs(v) < 100 for part in area.parts for c in part for v in c)
    assert min(top for part in area.parts for _, top, _ in part) >= View().y_max


def test_only_a_curve_is_shaded_and_a_hidden_one_is_not() -> None:
    for text in ("x = 2", "x^2 + y^2 = 4", "(1, 2)", "a = 2", "y = ("):
        graph = under(text)
        assert not shades(graph, read_graph(graph), View(), 800, 600) and not note(graph)
    hidden = Graph((GraphLine("y = x", hidden=True, shade=Shade(None, AREA)),))
    assert not shades(hidden, read_graph(hidden), View(), 800, 600)


# The other line


def test_the_other_line_hidden_changed_or_gone() -> None:
    graph = under("y = x + 2 {-1 < x < 2}", "y = 5", "y = x^2", to=2)
    hidden = graph.with_line(2, GraphLine("y = x^2", hidden=True))
    assert label(hidden) == ("Area", "= 4.5")  # still the edge
    waiting = graph.with_text(2, "x = 4")
    assert note(waiting) == "Not shaded: line 3, its other edge, is not a curve y = …"
    assert not shades(waiting, read_graph(waiting), View(), 800, 600)
    assert label(waiting.with_text(2, "y = x^2")) == ("Area", "= 4.5")
    assert graph.without_line(2).lines[0].shade is None
    fewer = graph.without_line(1)
    assert fewer.lines[0].shade == Shade(1, AREA) and label(fewer) == ("Area", "= 4.5")


def test_a_new_line_in_between_does_not_change_which_line_it_is() -> None:
    graph = under("y = x + 2 {-1 < x < 2}", "y = x^2", to=1)
    for at in (0, 1, 2, None):
        more = graph.with_new_line(at, "y = 7")
        (index,) = [i for i, line in enumerate(more.lines) if line.shade is not None]
        shade = more.lines[index].shade
        assert shade is not None and shade.to is not None
        assert more.lines[shade.to].text == "y = x^2"
        assert more.lines[len(graph.lines) if at is None else at].text == "y = 7"


def test_two_curves_have_an_area_but_no_integral() -> None:
    assert Shade(1, INTEGRAL).value is AREA


# Stored, and in words


def test_stored_and_read_again() -> None:
    lines = (
        GraphLine("y = x^2 {0 < x < 3}", shade=Shade(None, INTEGRAL)),
        GraphLine("y = x", "red", shade=Shade(0)),
        GraphLine("y = 1"),
    )
    assert Graph.from_json(Graph(lines).to_json()) == Graph(lines)
    # A graph without a shade is stored as it was before there were any.
    assert "shade" not in Graph(lines[2:]).to_json()


@pytest.mark.parametrize(
    "shade", ["3", '{"to": 9}', '{"to": -1}', '{"to": 0}', '{"to": "1"}', '{"to": true}', "[]"]
)
def test_a_damaged_shade_is_left_out(shade: str) -> None:
    source = f'{{"lines": [{{"text": "y = x", "shade": {shade}}}, {{"text": "y = 1"}}]}}'
    graph = Graph.from_json(source)
    assert [line.shade for line in graph.lines] == [None, None]


def test_a_line_that_cannot_be_read_does_not_move_the_other_edge() -> None:
    data = json.loads(under("y = x", "y = x^2", to=1).to_json())
    data["lines"].insert(0, 5)
    data["lines"][1]["shade"]["to"] = 2
    graph = Graph.from_json(json.dumps(data))
    assert graph.lines[0].shade == Shade(1, AREA)


def test_what_a_screen_reader_says() -> None:
    assert description(under("y = x^2 {0 < x < 3}")) == (
        "Graph of y = x^2 {0 < x < 3}, shaded to the x-axis, area 9"
    )
    assert description(under("y = sin(x) + 2 {0 < x < 3}", "y = x^2", to=1)).startswith(
        "Graph of y = sin(x) + 2 {0 < x < 3}, shaded to y = x^2, area about "
    )
    assert description(under("y = x", value=NO_VALUE)) == "Graph of y = x, shaded to the x-axis"


# LaTeX

SHADED = [
    under("y = x^2 {0 < x < 3}", value=INTEGRAL),
    under("y = x^2 {a < x < b}", "a = 1", "b = 3"),
    under("y = x^2", value=NO_VALUE),
    under("y = x + 2 {-1 < x < 2}", "y = x^2", to=1),
    under("y = x {0 < x < 3}", "y = 2x {1 < x < 4}", to=1),
    Graph(
        (
            GraphLine("y = x^2", "green", hidden=True),
            GraphLine("y = x + 2 {-1 < x < 2}", shade=Shade(0, AREA)),
            GraphLine("y = 3", "red", LineStyle.DOTTED, hidden=True, shade=Shade(None, AREA)),
        )
    ),
    under("y = x", "x = 4", to=1),
    under("y = x", "a = 4", to=1),
    under("y = x {x > 0}", "y = sqrt(x", to=1),
    under("(1, 2)", "y = x", to=1),
    Graph((GraphLine("y = x"), GraphLine("y = x", shade=Shade(0)), GraphLine("y = x", "red"))),
]


@pytest.mark.parametrize("graph", SHADED)
def test_lines_latex_lines_keeps_the_shade(graph: Graph) -> None:
    source = to_tikz(graph)
    read = from_tikz(source, graph)
    assert not read.problems and read.graph == graph
    # Without the lines to compare with, the code alone says it all.
    alone = from_tikz(source)
    assert not alone.problems and to_tikz(alone.graph) == source


def test_what_pgfplots_can_draw_is_code_not_a_comment() -> None:
    text = to_tikz(under("y = x^2 {a < x < b}", "a = 1", "b = 3", value=INTEGRAL))
    assert r"{x^2} \closedcycle; % Integral" in text and "domain=a:b" in text
    assert "fillbetween" not in text
    text = to_tikz(under("y = x + 2 {-1 < x < 2}", "y = x^2", to=1))
    assert "fill between[of=A and B,\n  soft clip={domain=-1:2}]; % Area" in text
    assert r"% needs \usepgfplotslibrary{fillbetween}" in text


AXIS = "\\begin{tikzpicture}\n\\begin{axis}[xmin=-8, xmax=8]\n%s\n\\end{axis}\\end{tikzpicture}"


def code(body: str) -> Code:
    return from_tikz(AXIS % body)


def test_shades_as_others_write_them() -> None:
    read = code(r"\addplot[blue, fill=blue!20, domain=0:2] {x^2} \closedcycle;")
    assert not read.problems
    (line,) = read.graph.lines
    assert line.shade == Shade() and line.colour == "blue"
    read = code(
        "\\addplot[name path=top, red] {x};\n\\addplot[name path=low, blue] {x^2};\n"
        "\\addplot[blue, opacity=0.2] fill between[of=top and low]; % area"
    )
    assert not read.problems
    assert [line.shade for line in read.graph.lines] == [None, Shade(0, AREA)]


@pytest.mark.parametrize(
    ("body", "line", "said"),
    [
        (r"\addplot[draw=none, fill=blue] {x^2} \closedcycle;", 3, "not here"),
        ("\\addplot[blue] {x};\n\\addplot[draw=none, fill=red] {x} \\closedcycle;", 4, "fill=blue"),
        ("\\addplot[blue] {x};\n\\addplot[blue] fill between[of=A and B];", 4, "named A"),
        (r"\addplot[blue, fill=blue] {x};", 3, "closedcycle"),
        (r"\addplot[blue] {x} \closedcycle;", 3, "fill=blue"),
        (r"\addplot[blue, fill=orange] {x} \closedcycle;", 3, "fill=orange"),
        (r"\addplot[blue] fill between;", 3, "of=A and B"),
        (r"\addplot[name path=A, blue] {x}; \addplot[blue] fill between[of=A and A];", 3, "two"),
        (r"\addplot[blue, opacity=0.5] {x};", 3, "opacity"),
        (r"\fill (0,0) circle (1);", 3, "closedcycle"),
    ],
)
def test_a_shade_that_is_not_right_says_so(body: str, line: int, said: str) -> None:
    problems = code(body).problems
    assert problems and problems[0].line == line and said in problems[0].text()
