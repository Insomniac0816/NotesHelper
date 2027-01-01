"""Inequalities in the graph sketcher (task 10.3): what each form fills, checked place by
place, its edges, the overlap of several and its corners, and regions kept through storing
and LaTeX."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Sequence
from itertools import pairwise

import pytest

from notes_helper.core import graph_region as region
from notes_helper.core.graph import (
    Graph,
    GraphLine,
    LineKind,
    LineStyle,
    Path,
    Shade,
    View,
    read_graph,
    read_line,
)
from notes_helper.core.graph_expr import parse, to_text
from notes_helper.core.graph_shade import description
from notes_helper.core.graph_tikz import Code, from_tikz, to_tikz

WIDTH, HEIGHT = 800.0, 600.0  # 50 px to a unit
VIEW = View()
type Test = Callable[[float, float], bool]
THREE = ("y < 2x + 1", "x + y <= 5", "y >= 0.5x - 1")


def graph(*lines: str, unwanted: bool = False, corners: bool = False) -> Graph:
    return Graph(tuple(map(GraphLine, lines)), unwanted=unwanted, corners=corners)


def holds(outlines: Sequence[Path], x: float, y: float) -> bool:
    """Whether a place is in what is filled, by the even-odd rule."""
    inside = False
    for outline in outlines:
        for (x0, y0), (x1, y1) in pairwise([*outline, outline[0]]):
            if (y0 > y) != (y1 > y) and x < x0 + (y - y0) / (y1 - y0) * (x1 - x0):
                inside = not inside
    return inside


def places() -> list[tuple[float, float]]:
    return [
        (-7.93 + i * 0.397, -5.93 + j * 0.411)
        for i in range(41)
        for j in range(29)
    ]  # fmt: skip


def near_edge(test: Test, x: float, y: float, by: float = 0.03) -> bool:
    around = {test(x + by * i, y + by * j) for i in (-1, 0, 1) for j in (-1, 0, 1)}
    return len(around) > 1


def check(outlines: Sequence[Path], test: Test) -> None:
    seen = {True: 0, False: 0}
    for x, y in places():
        if near_edge(test, x, y):
            continue
        assert holds(outlines, x, y) == test(x, y), (x, y)
        seen[test(x, y)] += 1
    assert min(seen.values()) > 10  # both sides were looked at


def filled(shown: Graph) -> tuple[region.Region, ...]:
    read = read_graph(shown)
    assert not read.errors()
    return region.filled(shown, read, VIEW, WIDTH, HEIGHT)


def meeting(shown: Graph, view: View = VIEW) -> str:
    return region.meeting(shown, read_graph(shown), view, WIDTH, HEIGHT)


# What is filled

FORMS: list[tuple[tuple[str, ...], Test]] = [
    (("y < 2x + 1",), lambda x, y: y < 2 * x + 1),
    (("2x + 1 > y",), lambda x, y: y < 2 * x + 1),
    (("x >= 0",), lambda x, y: x >= 0),
    (("x + y <= 5",), lambda x, y: x + y <= 5),
    (("3 - 2y > x",), lambda x, y: 3 - 2 * y > x),
    (("x^2 + y^2 < 4",), lambda x, y: x * x + y * y < 4),
    (("1 <= x^2 + y^2 < 9",), lambda x, y: 1 <= x * x + y * y < 9),
    (("0 < x < 3",), lambda x, y: 0 < x < 3),
    (("3 >= y > -1",), lambda x, y: 3 >= y > -1),
    (("x < y < 2x",), lambda x, y: x < y < 2 * x),
    (("y < x^2 - 3",), lambda x, y: y < x * x - 3),
    (("x > y^2 - 3",), lambda x, y: x > y * y - 3),
    (("x y > 1",), lambda x, y: x * y > 1),
    (("|x| + |y| <= 3",), lambda x, y: abs(x) + abs(y) <= 3),
    (("y > 3sin(4x)",), lambda x, y: y > 3 * math.sin(4 * x)),
    # With sliders, and with a part to draw.
    (("y <= a x + b", "a = -2", "b = a + 1"), lambda x, y: y <= -2 * x - 1),
    (("a y < x", "a = -2"), lambda x, y: -2 * y < x),
    (("x^2 + y^2 < r^2", "r = 3"), lambda x, y: x * x + y * y < 9),
    (("y < 2x + 1 {0 < x < 3}",), lambda x, y: y < 2 * x + 1 and 0 < x < 3),
    (("y > x^2 - 4 {y < x}",), lambda x, y: x * x - 4 < y < x),
    (("x^2 + y^2 < 16 {x > 0}{y < x}",), lambda x, y: x * x + y * y < 16 and x > 0 and y < x),
    # Where a side has no value nothing is filled.
    (("y < ln(x)",), lambda x, y: x > 0 and y < math.log(x)),
    (("y > ln(x)",), lambda x, y: x > 0 and y > math.log(x)),
    (("y < 1/x",), lambda x, y: y < 1 / x),
    (("y >= 1/x",), lambda x, y: y >= 1 / x),
    (("y <= sqrt(x^2 - 4)",), lambda x, y: abs(x) >= 2 and y <= math.sqrt(x * x - 4)),
    (("x^2 + sqrt(y) < 4",), lambda x, y: y >= 0 and x * x + math.sqrt(y) < 4),
]  # fmt: skip


@pytest.mark.parametrize(("lines", "test"), FORMS, ids=[lines[0] for lines, _ in FORMS])
def test_each_form_fills_its_side(lines: tuple[str, ...], test: Test) -> None:
    (one,) = filled(graph(*lines))
    check(one.outlines, test)


@pytest.mark.parametrize(("lines", "test"), FORMS, ids=[lines[0] for lines, _ in FORMS])
def test_the_part_not_wanted_is_all_the_rest(lines: tuple[str, ...], test: Test) -> None:
    """Also where there is no value: left clear, it would look like the answer."""
    (one,) = filled(graph(*lines, unwanted=True))
    check(one.outlines, lambda x, y: not test(x, y))


def test_a_strip_thinner_than_the_steps() -> None:
    (one,) = filled(graph("y < x^2 {1 < x < 1.01}"))
    assert holds(one.outlines, 1.005, 0) and not holds(one.outlines, 1.02, 0)


def test_nothing_is_filled_where_nothing_holds() -> None:
    for text in ("3 < x < 0", "y < sqrt(-1)", "x^2 + y^2 < -1", "y < x^2 {1 < x < 0}"):
        assert filled(graph(text)) == ()


def test_a_hidden_region_is_not_filled() -> None:
    shown = Graph((GraphLine("y < x", hidden=True), GraphLine("y > 0")))
    assert [one.index for one in filled(shown)] == [1]


# Its edges


def edges(shown: Graph) -> dict[LineStyle, tuple[Path, ...]]:
    drawn = region.drawn(shown, read_graph(shown), VIEW, WIDTH, HEIGHT)
    return {one.style: one.paths for one in drawn}


@pytest.mark.parametrize(
    ("sign", "style"),
    [
        ("<", LineStyle.DASHED),
        (">", LineStyle.DASHED),
        ("<=", LineStyle.SOLID),
        (">=", LineStyle.SOLID),
        ("\u2264", LineStyle.SOLID),
        ("=<", LineStyle.SOLID),
    ],
)
@pytest.mark.parametrize("text", ["y {} 2x + 1", "x {} 2", "x^2 + y^2 {} 9"])
def test_the_sign_sets_the_edge(text: str, sign: str, style: LineStyle) -> None:
    line = GraphLine(text.format(sign), style=LineStyle.DOTTED)
    assert list(edges(Graph((line,)))) == [style]  # whatever style the line has


def test_each_sign_has_its_own_edge() -> None:
    both = edges(graph("0 < x <= 3"))
    assert {x for path in both[LineStyle.DASHED] for x, _ in path} == {0}
    assert {x for path in both[LineStyle.SOLID] for x, _ in path} == {3}
    ring = edges(graph("1 <= x^2 + y^2 < 9"))
    for style, radius in ((LineStyle.SOLID, 1), (LineStyle.DASHED, 3)):
        for x, y in (p for path in ring[style] for p in path):
            assert math.hypot(x, y) == pytest.approx(radius, abs=0.01)


def test_an_edge_ends_where_the_region_does() -> None:
    """x < y < 2x is only above 0: neither of its edges goes on below."""
    (path,) = edges(graph("x < y < 2x"))[LineStyle.DASHED][:1]
    assert min(x for x, _ in path) == pytest.approx(0, abs=0.01)
    limited = graph("y < 2x + 1 {0 < x < 2}")
    (path,) = edges(limited)[LineStyle.DASHED]
    assert (path[0][0], path[-1][0]) == pytest.approx((0, 2), abs=1e-6)
    (one,) = filled(limited)  # and where the brackets cut there is a thin side
    assert sorted(cut[0][0] for cut in one.cuts) == [0, 2]


def test_no_edge_across_a_gap() -> None:
    for path in edges(graph("y >= 1/x"))[LineStyle.SOLID]:
        assert len({x > 0 for x, _ in path}) == 1


# What a line says


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("y <", "Something is missing after <"),
        ("< 3", "Something is missing before <"),
        ("0 < x <", "Something is missing after <"),
        ("y = x < 3", "Use = or a sign such as < in a line, not both"),
        ("0 < x < y < 3", "Use at most two signs in a line, such as 0 < x < 3"),
        ("2 < 3", "There is no x or y in this line, so there is nothing to draw"),
    ],
)
def test_what_is_wrong_with_a_line(text: str, said: str) -> None:
    assert read_line(text).error == said


def test_a_letter_needs_a_value() -> None:
    assert "“a” a value first" in read_graph(graph("y < a x")).errors()[0]
    assert "“b” a value first" in read_graph(graph("y < x {x < b}")).errors()[0]


def test_how_a_region_is_typeset() -> None:
    assert read_line("0 <= x < 3").latex() == r"0 \le x < 3"
    assert read_line("y < 2x {x > 0}").latex() == r"y < 2 x\;\left\{x > 0\right\}"


@pytest.mark.parametrize(
    ("text", "solved"),
    [
        ("x + y - 5", "5 - x"),
        ("2y - x - 4", "0.5x + 2"),
        ("x - 3 - 2y", "0.5x - 1.5"),
        ("-y - x", "-x"),
        ("3y", "0"),
        ("y/2 + sin(x)", "-2sin(x)"),
    ],
)
def test_solved_for_y(text: str, solved: str) -> None:
    found = region.solved(parse(text), "y")
    assert found is not None and to_text(found[1]) == solved


@pytest.mark.parametrize("text", ["y^2 - x", "x y - 1", "y - y", "x + 1", "y + sin(y)"])
def test_not_to_be_solved_for_y(text: str) -> None:
    assert region.solved(parse(text), "y") is None


# Several


def overlap_of(shown: Graph) -> tuple[Path, ...]:
    (*_, last) = filled(shown)
    assert last.index is None
    return last.outlines


def test_the_overlap_of_three() -> None:
    shown = graph(*THREE)
    check(overlap_of(shown), lambda x, y: y < 2 * x + 1 and x + y <= 5 and y >= 0.5 * x - 1)
    assert [one.index for one in filled(shown)] == [0, 1, 2, None]
    assert meeting(shown) == ""


def test_the_overlap_of_curves() -> None:
    check(
        overlap_of(graph("x^2 + y^2 <= 9", "(x - 2)^2 + y^2 < 9", "y > 0.3x")),
        lambda x, y: x * x + y * y <= 9 and (x - 2) ** 2 + y * y < 9 and y > 0.3 * x,
    )
    check(
        overlap_of(graph("y > x^2 - 4", "x > y^2 - 3")),
        lambda x, y: y > x * x - 4 and x > y * y - 3,
    )
    check(
        overlap_of(graph("y <= a x + 2", "a = 0.5", "y > x^2 - 3", "x >= -1")),
        lambda x, y: y <= 0.5 * x + 2 and y > x * x - 3 and x >= -1,
    )


def test_no_overlap_to_fill_for_one_region_or_the_part_not_wanted() -> None:
    hidden = Graph((GraphLine("y < x"), GraphLine("y > 0", hidden=True)))
    for shown in (graph("y < x", "y = 2"), graph(*THREE, unwanted=True), hidden):
        assert all(one.index is not None for one in filled(shown))
        assert meeting(shown) == ""


@pytest.mark.parametrize(
    ("lines", "said"),
    [
        (("y > x + 2", "y <= x - 2"), "No overlap: no place is in both regions"),
        (("x < 0", "y < 0", "x + y > 1"), "No overlap: no place is in all 3 regions"),
        (("x < 2", "x > 2"), "No overlap: no place is in both regions"),
        (("x < 2", "x >= 2"), "No overlap: no place is in both regions"),
        (("x <= 2", "x >= 2"), region.ALONG_EDGE),
        (("x <= 2", "x >= 2", "y > 0"), region.ALONG_EDGE),
        (("x <= 0.1 + 0.2", "x >= 0.3"), region.ALONG_EDGE),  # but for rounding
        (("x <= 0", "y <= 0", "x + y >= 0"), region.AT_POINT),
        (("x < 0", "y <= 0", "x + y >= 0"), "No overlap: no place is in all 3 regions"),
        (("x > 20", "y > 0"), region.OUTSIDE),
        (("x > 0", "x < 0.001", "y > 0", "y < 0.001"), region.TOO_SMALL),
        (("3 < x < 1", "y > 0"), "No overlap: no place is in both regions"),
        (("x^2 + y^2 < 4", "(x - 5)^2 + y^2 < 4"), region.NONE_SHOWN),
        (("x^2 + y^2 <= 4", "x >= 2"), region.TOUCH),
        (("x^2 + y^2 < 4", "x >= 2"), region.NONE_SHOWN),
        (("y >= x^2", "y <= 0"), region.TOUCH),
        (("y > x^2", "y <= 0"), region.NONE_SHOWN),
        (("y >= x^2 + 0.001", "y <= 0"), region.NONE_SHOWN),
        (("x^2 + y^2 < 4", "x > 1.9999"), region.TOO_SMALL),
        (("x^2 + y^2 < 4", "x > 30"), region.NONE_SHOWN),
    ],
)
def test_what_is_said_without_an_overlap(lines: tuple[str, ...], said: str) -> None:
    assert meeting(graph(*lines)) == said


def test_the_overlap_comes_into_view() -> None:
    shown = graph("x > 20", "y > 0")
    assert meeting(shown, View(10, 30, -5, 10)) == ""


# The corners


def marked(*lines: str) -> list[tuple[str, bool]]:
    shown = graph(*lines, corners=True)
    return [(c.label, c.closed) for c in region.corners(shown, read_graph(shown))]


def test_corners_with_their_numbers() -> None:
    assert marked(*THREE) == [
        ("\u2248 (\u22121.333, \u22121.667)", False),  # rounded, and on a dashed edge
        ("\u2248 (1.333, 3.667)", False),
        ("(4, 1)", True),
    ]


def test_corners_of_linear_programming() -> None:
    found = marked("x >= 0", "y >= 0", "x + 2y <= 14", "3x + y <= 12")
    assert found == [("(0, 0)", True), ("(0, 7)", True), ("(2, 6)", True), ("(4, 0)", True)]


def test_an_edge_that_adds_nothing_has_no_corner() -> None:
    assert marked("x >= 0", "y >= 0", "x + y <= 2", "x + y <= 9") == [
        ("(0, 0)", True),
        ("(0, 2)", True),
        ("(2, 0)", True),
    ]


def test_no_corners_unless_wanted_and_straight() -> None:
    plain = graph(*THREE)
    assert region.corners(plain, read_graph(plain)) == ()
    assert marked("x^2 + y^2 < 4", "y > x") == []
    assert marked("y > x + 2", "y <= x - 2") == []
    assert meeting(graph("x^2 + y^2 < 4", "y > x", corners=True)) == region.NOT_STRAIGHT


# In words


def test_in_words() -> None:
    assert description(graph("y < x")) == "Graph of the region y < x"
    said = description(graph("y = x^2", *THREE, corners=True))
    assert said == (
        "Graph of y = x^2 and the regions y < 2x + 1, x + y <= 5 and y >= 0.5x - 1, which"
        " overlap, corners about (-1.333, -1.667), about (1.333, 3.667), (4, 1)"
    )
    assert description(graph("y > x + 2", "y <= x - 2")).endswith(
        "No overlap: no place is in both regions"
    )
    assert description(graph("y < x", unwanted=True)).endswith("with the part not wanted shaded")


# Storing


def test_stored_and_opened_again() -> None:
    shown = graph(*THREE, unwanted=True, corners=True)
    assert Graph.from_json(shown.to_json()) == shown


def test_a_graph_from_before_is_written_as_it_was() -> None:
    plain = Graph((GraphLine("y = x^2", shade=Shade()),))
    data = json.loads(plain.to_json())
    assert set(data) == {"lines", "view", "labels", "grid"}
    assert Graph.from_json(json.dumps(data)) == plain


def test_a_graph_with_only_the_switches_on_is_blank() -> None:
    assert Graph(unwanted=True, corners=True).is_blank()


# LaTeX

WRITTEN = [
    THREE,
    ("x >= 0", "y >= 0", "x + y <= 5"),
    ("0 < x <= 3", "x < -2"),
    ("y < ln(x)", "y > x^2 {0 < x < 3}"),
    ("y < a x + 2", "a = 0.5", "x > a", "2y > normal(0, 1)"),
]
KEPT = [
    ("x^2 + y^2 < 4", "x > y^2", "1 < y < 3", "x < y < 2x"),
    ("y < 1/x", "y < tan(x)", "y <= sqrt(x^2 - 4)", "y > floor(x)"),
    ("a y < x", "a = 2", "x > 0 {y > 0}", "y < x {y > 0}"),
]


@pytest.mark.parametrize("lines", [*WRITTEN, *KEPT])
@pytest.mark.parametrize("unwanted", [False, True])
@pytest.mark.parametrize("corners", [False, True])
def test_lines_latex_lines(lines: tuple[str, ...], unwanted: bool, corners: bool) -> None:
    shown = Graph(
        tuple(
            GraphLine(text, colour, LineStyle.DOTTED if text[0] == "y" else LineStyle.SOLID)
            for text, colour in zip(lines, ("blue", "red", "green", "white"), strict=False)
        ),
        unwanted=unwanted,
        corners=corners,
    )
    code = to_tikz(shown)
    assert from_tikz(code, shown) == Code(shown, (), from_tikz(code, shown).kept)
    # Without the graph it came from, it still fills the same.
    fresh = from_tikz(code)
    assert not fresh.problems
    assert (fresh.graph.unwanted, fresh.graph.corners) == (unwanted, corners)
    kinds = [read_line(line.text).kind for line in fresh.graph.lines]
    assert kinds.count(LineKind.REGION) == sum(
        "=" not in t.replace("<=", "").replace(">=", "") for t in lines
    )
    for one, other in zip(filled(shown), filled(fresh.graph), strict=True):
        for x, y in places()[::7]:
            assert holds(one.outlines, x, y) == holds(other.outlines, x, y)


def test_what_pgfplots_can_fill_is_written() -> None:
    for lines in WRITTEN:
        assert "% line:" not in to_tikz(graph(*lines))
    for lines in KEPT:
        code = to_tikz(graph(*lines))
        for text in lines:
            assert text == "a = 2" or f"% line: {text} (blue)" in code


def test_the_code_of_a_region() -> None:
    code = to_tikz(graph("x + y <= 5"))
    assert (
        "\\addplot[blue] {5 - x};\n"
        "\\addplot[draw=none, fill=blue, fill opacity=0.25] {5 - x}\n"
        "  |- (rel axis cs:0,0) -| (current plot begin) -- cycle; % x + y <= 5"
    ) in code
    assert "% overlap" not in code and "% regions" not in code


def test_the_overlap_and_the_corners_are_written() -> None:
    code = to_tikz(graph(*THREE, corners=True))
    assert code.count("% overlap") == 1 and code.count("% corners") == 2
    assert "(4,1) [$(4, 1)$]" in code and r"[$\approx (1.333, 3.667)$]" in code
    assert "% overlap" not in to_tikz(graph(*THREE, unwanted=True))
    assert "% overlap" not in to_tikz(graph("x < 0", "x > 1"))


def test_a_region_changed_in_the_code() -> None:
    before = graph("y < 2x + 1", "x > 2")
    code = to_tikz(before).replace("2*x + 1", "3*x").replace("blue, dashed]", "blue]")
    code = code.replace("axis cs:2,0", "axis cs:4,0")
    read = from_tikz(code, before)
    assert not read.problems
    assert [line.text for line in read.graph.lines] == ["y <= 3x", "x >= 4"]


def test_a_fill_without_its_edge_is_named() -> None:
    code = to_tikz(graph("y < 2x + 1")).replace(
        "\\addplot[blue, dashed] {2*x + 1};", "\\addplot[blue, dashed] {2*x};"
    )
    (problem,) = from_tikz(code).problems
    assert "it fills beside a line that is not here" in problem.message


def test_a_shade_waits_while_its_line_is_a_region() -> None:
    shown = Graph((GraphLine("y < x^2", shade=Shade()), GraphLine("y = x", shade=Shade(0))))
    read = from_tikz(to_tikz(shown), shown)
    assert read.graph == shown and not read.problems
