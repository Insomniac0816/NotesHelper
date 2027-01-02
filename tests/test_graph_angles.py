"""Radians and degrees in a graph (task 10.8): the values, the numbers of an axis, a graph
changed from one unit to the other, and the unit in LaTeX."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from itertools import pairwise

import pytest

from notes_helper.core.graph import (
    Graph,
    GraphLine,
    GraphRead,
    Shade,
    ShadeValue,
    View,
    read_graph,
    read_line,
    ticks,
)
from notes_helper.core.graph_angles import angle_label, angle_ticks, axis_ticks, in_unit
from notes_helper.core.graph_expr import compiled, constant
from notes_helper.core.graph_shade import description, notes
from notes_helper.core.graph_tikz import Code, from_tikz, to_tikz, with_view

WIDE = View(-360, 360, -2, 2)
AXIS = "\\begin{tikzpicture}\n\\begin{axis}[%s]\n%s\n\\end{axis}\n\\end{tikzpicture}"


def value(text: str, degrees: bool) -> float:
    tree = read_line(f"a = {text}", degrees).tree
    assert tree is not None
    return constant(tree)


def graph(*lines: str, degrees: bool = False, view: View | None = None) -> Graph:
    usual = WIDE if degrees else View()
    made = tuple(map(GraphLine, lines))
    return Graph(made, view or usual, degrees=degrees, x_angle=degrees)


def texts(one: Graph) -> list[str]:
    return [line.text for line in one.lines]


def height(read: GraphRead, x: float) -> float:
    """Of the first line at ``x``."""
    tree = read.lines[0].tree
    assert tree is not None
    return compiled(tree, read.values)(x, 0)


# Values


@pytest.mark.parametrize(
    ("name", "degrees", "radians", "known"),
    [
        ("sin", "30", "pi/6", 0.5),
        ("cos", "60", "pi/3", 0.5),
        ("tan", "45", "pi/4", 1.0),
        ("sec", "60", "pi/3", 2.0),
        ("csc", "30", "pi/6", 2.0),
        ("cot", "45", "pi/4", 1.0),
        ("sin", "-90", "-pi/2", -1.0),
        ("cos", "540", "3pi", -1.0),
        ("sin", "20", "pi/9", 0.3420201433),
    ],
)
def test_trig_takes_the_unit(name: str, degrees: str, radians: str, known: float) -> None:
    assert value(f"{name}({degrees})", True) == pytest.approx(known)
    assert value(f"{name}({radians})", False) == pytest.approx(known)
    for unit in (True, False):  # 30° says its own unit
        assert value(f"{name}(({degrees})°)", unit) == pytest.approx(known)


@pytest.mark.parametrize(
    ("text", "degrees"),
    [("arcsin(0.5)", 30), ("arccos(0.5)", 60), ("arctan(1)", 45), ("arcsin(-1)", -90)],
)
def test_inverse_trig_gives_the_unit(text: str, degrees: float) -> None:
    assert value(text, True) == pytest.approx(degrees)
    assert value(text, False) == pytest.approx(math.radians(degrees))


def test_degrees_are_exact_where_a_student_knows_the_value() -> None:
    for text, known in (("sin(180)", 0), ("cos(90)", 0), ("sin(30)", 0.5), ("tan(180)", 0)):
        assert value(text, True) == known
    assert math.isnan(height(read_graph(graph("y = tan(x)", degrees=True)), 90))


@pytest.mark.parametrize("name", ["sinh", "cosh", "tanh", "exp", "sqrt"])
def test_other_functions_never_change(name: str) -> None:
    assert value(f"{name}(2)", True) == value(f"{name}(2)", False)


@pytest.mark.parametrize("sign", ["°", "º", "˚"])
def test_the_sign_by_itself_is_an_angle(sign: str) -> None:
    assert value(f"30{sign}", True) == 30
    assert value(f"30{sign}", False) == pytest.approx(math.pi / 6)
    assert value(f"2(30{sign})", True) == 60


def test_a_degree_sign_in_latex() -> None:
    assert r"{30}^{\circ}" in read_line("y = sin(x + 30°)").latex()
    assert "°" not in read_line("y = sin(x) + arctan(x)", True).latex()


# The numbers of an axis


@pytest.mark.parametrize(
    ("number", "degrees", "label"),
    [
        (math.pi, False, "π"),
        (-math.pi, False, "-π"),
        (1.5 * math.pi, False, "3π/2"),
        (-math.pi / 12, False, "-π/12"),
        (20 * math.pi, False, "20π"),
        (0.25, False, "0.25"),
        (-270, True, "-270°"),
        (0.5, True, "0.5°"),
    ],
)
def test_how_an_angle_is_written(number: float, degrees: bool, label: str) -> None:
    assert angle_label(number, degrees=degrees) == label


@pytest.mark.parametrize(
    ("half", "labels"),
    [
        (0.9, ["π/12", "π/6", "π/4"]),
        (8, ["π/2", "π", "3π/2", "2π", "5π/2"]),
        (16, ["π", "2π", "3π", "4π", "5π"]),
    ],
)
def test_the_steps_of_pi_follow_the_zoom(half: float, labels: list[str]) -> None:
    numbers = angle_ticks(-half, half, 800, degrees=False).numbers
    assert [angle_label(n, degrees=False) for n in numbers if n > 0] == labels


@pytest.mark.parametrize(
    ("half", "step"), [(30, 5), (60, 10), (90, 15), (180, 30), (360, 90), (720, 180), (1800, 360)]
)
def test_the_steps_in_degrees_follow_the_zoom(half: float, step: float) -> None:
    numbers = angle_ticks(-half, half, 800, degrees=True).numbers
    assert min(n for n in numbers if n > 0) == step


@pytest.mark.parametrize("degrees", [True, False])
def test_numbers_are_never_too_close_at_any_zoom(degrees: bool) -> None:
    for k in range(-40, 90):
        half = 1.2**k
        both = angle_ticks(-half, half, 700, degrees=degrees)
        assert 1 <= sum(n > 0 for n in both.numbers) <= 6
        places = sorted({*both.numbers, 0.0})
        apart = min(b - a for a, b in pairwise(places))
        assert apart * 350 / half >= 59.9
        assert set(both.numbers) <= set(both.grid)


def test_a_small_picture_has_numbers_too() -> None:
    for k in range(-10, 40):
        half = 30 * 1.2**k
        assert angle_ticks(-half, half, 225, degrees=True).numbers, half


# A graph saved before


def test_a_graph_saved_before_is_as_it_was() -> None:
    old = replace(graph("y = sin(x)", "a = arctan(2)"), grid=False)
    data = json.loads(old.to_json())
    assert not {"degrees", "angles"} & data.keys()
    again = Graph.from_json(old.to_json())
    assert again == old and not (again.degrees or again.x_angle or again.y_angle)
    assert axis_ticks(old, "x", old.view, 700) == ticks(-8, 8, 700)
    assert to_tikz(old).count("trig format plots=rad") == 1 and "tick" not in to_tikz(old)


def test_the_unit_is_kept_with_the_graph() -> None:
    for one in (graph("y = sin(x)", degrees=True), replace(graph("y = x"), y_angle=True)):
        assert Graph.from_json(one.to_json()) == one
    assert Graph(degrees=True, x_angle=True).is_blank()


# From one unit to the other


@pytest.mark.parametrize(
    ("degrees", "radians"),
    [
        (["y = sin(30)"], ["y = sin(pi/6)"]),
        (["y = sin(x + 30)"], ["y = sin(x + pi/6)"]),
        (["y = 3sin^2(2x - 45) + 30"], ["y = 3sin^2(2x - pi/4) + 30"]),
        (["y = sin(2(x + 30))"], ["y = sin(2(x + pi/6))"]),
        (["y = sin(x) {0 < x < 180}"], ["y = sin(x) {0 < x < pi}"]),
        (["y = arctan(x) + 90"], ["y = arctan(x) + pi/2"]),
        (["(30, 0.5), (90, 1)", "y = sin(x)"], ["(pi/6, 0.5), (pi/2, 1)", "y = sin(x)"]),
        (["x = 90", "y = cos(x)"], ["x = pi/2", "y = cos(x)"]),
        (["0 < x < 180", "y < sin(x)"], ["0 < x < pi", "y < sin(x)"]),
        (["y = sin(x + 47.3)"], ["y = sin(x + 0.82554)"]),
        (["a = sin(30)", "y = a x"], ["a = sin(pi/6)", "y = a x"]),
        (["f(x) = sin(x + 60)", "y = 2"], ["f(x) = sin(x + pi/3)", "y = 2"]),
        # Nothing here is an angle, or it says its own unit.
        (["y = x^2 {0 < x < 3}", "y = sinh(x + 30)"],) * 2,
        (["y = sin(x + 30°)"],) * 2,
    ],
)
def test_typed_angles_go_there_and_back(degrees: list[str], radians: list[str]) -> None:
    start = graph(*degrees, degrees=True)
    there = in_unit(start, False)
    assert texts(there) == radians and not there.degrees
    back = in_unit(there, True)
    assert texts(back) == degrees and back.degrees
    assert back.view.x_max == pytest.approx(360)


@pytest.mark.parametrize(
    "lines",
    [
        ["y = sin(x + 30) + cos(2x)"],
        ["y = a sin(x + a)", "a = 30"],  # a is an angle and a height
        ["y = sin(a x + b)", "a = 2", "b = 15"],
        ["y = arctan(x/40) - 20"],
        ["y = sin(x^2)"],
        ["y = tan(x/2 - 10)/3"],
        ["y = 2arctan(x) + b", "b = 45"],
        ["y = sin(arctan(x) + 30)"],
    ],
)
def test_the_picture_is_the_same_in_the_other_unit(lines: list[str]) -> None:
    start = graph(*lines, degrees=True)
    there = in_unit(start, False)
    first, second = read_graph(start), read_graph(there)
    assert not first.errors() and not second.errors()
    across, up = there.view.width / start.view.width, there.view.height / start.view.height
    for x in (-200.0, -31, 0, 12, 77, 300):
        before = height(first, x)
        assert height(second, x * across) == pytest.approx(before * up, abs=1e-3, rel=1e-3)


@pytest.mark.parametrize(
    ("lines", "first"),
    [
        (("a = 3", "c = 2a"), "a = 3"),  # no angle anywhere
        (("a = 3", "b = 2a", "c = 3b", "y = c x", "y = sin(x)"), "a = 3"),
        (("a = pi/6", "c = 2a", "y = sin(x + c)"), "a = 30"),
        (("a = pi/6", "c = 2a", "d = c", "y = sin(x) + sin(d)"), "a = 30"),
    ],
)
def test_a_number_that_others_use_is_an_angle_only_if_they_are(
    lines: tuple[str, ...], first: str
) -> None:
    there = in_unit(Graph(tuple(map(GraphLine, lines))), True)
    assert [line.text for line in there.lines] == [first, *lines[1:]]


def test_a_slider_that_is_an_angle_keeps_its_slider() -> None:
    lines = (GraphLine("y = sin(x + a)"), GraphLine("a = 30", low=0, high=90))
    start = replace(graph(degrees=True), lines=lines)
    there = in_unit(start, False)
    slider = there.lines[1]
    assert slider.text == "a = 0.523599" and slider.high == pytest.approx(math.pi / 2, abs=1e-5)
    back = in_unit(there, True).lines[1]
    assert (back.text, back.low, back.high) == ("a = 30", 0, 90)


def test_pi_times_x_is_not_an_axis_of_angles() -> None:
    start = graph("y = sin(pi x)")
    there = in_unit(start, True)
    assert texts(there) == ["y = sin(180x)"] and there.view == start.view and not there.x_angle
    assert texts(in_unit(there, False)) == ["y = sin(pi x)"]


def test_the_view_and_the_ticks_follow_the_axis_with_angles() -> None:
    sine = in_unit(graph("y = sin(x)"), True)
    assert sine.view.x_max == pytest.approx(458.4) and sine.view.y_max == 6
    assert sine.x_angle and not sine.y_angle
    assert in_unit(sine, False).view == View() and in_unit(sine, False).x_angle
    arctan = in_unit(graph("y = arctan(x)"), True)
    assert arctan.view.x_max == 8 and arctan.view.y_max == pytest.approx(343.8)
    assert arctan.y_angle and not arctan.x_angle
    assert in_unit(Graph(), True).x_angle  # ready for a sine


def test_a_line_with_an_error_is_left() -> None:
    start = graph("y = sin(x", "y = ", "", "y = sin(x + 30)", degrees=True)
    assert texts(in_unit(start, False)) == ["y = sin(x", "y = ", "", "y = sin(x + pi/6)"]


# What is said


def test_an_area_in_degrees_says_so() -> None:
    shade = Shade(value=ShadeValue.INTEGRAL)
    one = replace(graph(degrees=True), lines=(GraphLine("y = sin(x) {0 < x < 2}", shade=shade),))
    assert notes(one, read_graph(one)) == {0: "Measured with x in degrees"}
    plain = replace(graph(), lines=(GraphLine("y = sin(x) {0 < x < 2}", shade=shade),))
    assert not notes(plain, read_graph(plain))


def test_the_description_names_degrees() -> None:
    assert (
        description(graph("y = sin(x)", degrees=True)) == "Graph of y = sin(x), angles in degrees"
    )
    assert description(graph("y = sin(x)")) == "Graph of y = sin(x)"


# LaTeX


def code(options: str, body: str) -> Code:
    return from_tikz(AXIS % (options, body))


@pytest.mark.parametrize("degrees", [True, False])
@pytest.mark.parametrize(("x", "y"), [(True, False), (False, True), (True, True), (False, False)])
def test_unit_and_numbers_go_to_latex_and_back(degrees: bool, x: bool, y: bool) -> None:
    lines = ("y = sin(x + 30°) {0 < x < 90}", "a = 30°", "b = arcsin(0.5)", "y = arctan(x) + a")
    one = replace(graph(*lines, degrees=degrees), x_angle=x, y_angle=y)
    for before in (one, None):
        read = from_tikz(to_tikz(one), before)
        assert not read.problems and not read.kept
        back = read.graph
        assert (back.degrees, back.x_angle, back.y_angle) == (degrees, x, y)
        assert before is None or back == one
        first, second = read_graph(one), read_graph(back)
        assert sorted(s.values["a"] for s in (first, second)) == pytest.approx(
            [30 if degrees else math.pi / 6] * 2
        )


def test_what_is_written_for_the_numbers() -> None:
    assert "  trig format plots=deg,\n  xtick distance=180," in to_tikz(
        graph("y = x", degrees=True)
    )
    text = to_tikz(replace(graph("y = sin(x)"), x_angle=True))
    assert "xticklabels={$-2\\pi$, $-\\pi$, $\\pi$, $2\\pi$}," in text
    text = to_tikz(replace(graph("y = sin(x)", view=View(-4, 4, -3, 3)), x_angle=True))
    assert "$-\\pi/2$" in text


@pytest.mark.parametrize("degrees", [True, False])
def test_the_numbers_in_latex_follow_the_view(degrees: bool) -> None:
    one = replace(graph("y = sin(x)", degrees=degrees), x_angle=True)
    far = replace(one, view=View(-40, 40, -30, 30))
    read = from_tikz(with_view(to_tikz(one), one.view, far.view))
    assert read.graph == far and not read.problems
    tick = next(line for line in to_tikz(far).splitlines() if "xtick" in line)
    assert tick in with_view(to_tikz(one), one.view, far.view)


@pytest.mark.parametrize(
    ("options", "body", "line", "degrees"),
    [
        ("", "\\addplot {sin(x)};", "y = sin(x)", True),  # as pgfplots has it
        ("", "\\addplot {atan(x)};", "y = arctan(x)", True),
        ("", "\\addplot {sin(deg(x))};", "y = sin(x)", False),
        ("", "\\addplot {rad(atan(x))};", "y = arctan(x)", False),
        ("", "\\addplot {x^2}; % sin(x)", "y = x^2", False),
        ("trig format plots=rad", "\\addplot {sin(x)};", "y = sin(x)", False),
        ("trig format plots=deg", "\\addplot {sin(x + 30)};", "y = sin(x + 30)", True),
    ],
)
def test_the_unit_of_a_pasted_plot(options: str, body: str, line: str, degrees: bool) -> None:
    read = code(options, body)
    assert not read.problems and texts(read.graph) == [line] and read.graph.degrees is degrees


def test_labels_that_are_no_angles_are_still_not_supported() -> None:
    read = code("xtick={1,2},xticklabels={low,high}", "\\addplot {x};")
    assert [p.text() for p in read.problems] and not read.graph.x_angle
    assert code("xtick={1,2},xticklabels={1,2}", "\\addplot {x};").problems
    close = replace(graph("y = sin(x)", view=View(-0.2, 0.2, -1, 1)), x_angle=True)
    assert from_tikz(to_tikz(close)).graph == close
    good = code("xtick={1.57,3.14},xticklabels={$\\frac{\\pi}{2}$,$\\pi$}", "\\addplot {x};")
    assert not good.problems and good.graph.x_angle
