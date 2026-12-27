"""The graph model (task 8.10): what each line means, what is drawn, moving about, and its
stored form."""

from __future__ import annotations

import json
import math
import time
from itertools import pairwise

import pytest

from notes_helper.core.graph import (
    MAX_LINES,
    Drawn,
    Graph,
    GraphLine,
    LineKind,
    LineStyle,
    View,
    draw,
    read_graph,
    read_line,
    slider_step,
    slider_value,
    ticks,
)
from notes_helper.core.graph_shade import description


def graph(*lines: str) -> Graph:
    return Graph(tuple(GraphLine(text) for text in lines))


def drawn(*lines: str, view: View | None = None) -> tuple[Drawn, ...]:
    g = graph(*lines)
    return draw(g, read_graph(g), view or View(), 800, 600)


def points(one: Drawn) -> list[tuple[float, float]]:
    return [p for path in one.paths for p in path]


# What a line means


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("", LineKind.EMPTY),
        ("   ", LineKind.EMPTY),
        ("y = x^2", LineKind.CURVE),
        ("x^2", LineKind.CURVE),
        ("f(x) = x + 1", LineKind.CURVE),
        ("x = 2", LineKind.SIDEWAYS),
        ("x = y^2", LineKind.SIDEWAYS),
        ("x^2 + y^2 = 4", LineKind.EQUATION),
        ("(1, 2)", LineKind.POINTS),
        ("(1, 2), (3, 4)", LineKind.POINTS),
        ("a = 2", LineKind.SLIDER),
        ("a = -1.5", LineKind.SLIDER),
        ("b = 2a", LineKind.VALUE),
        ("y = x {0 < x < 3}", LineKind.CURVE),
        ("y = sqrt(x", LineKind.ERROR),
        ("= 3", LineKind.ERROR),
        ("y = x = 2", LineKind.ERROR),
        ("(1, 2", LineKind.ERROR),
        ("y = x {0 <", LineKind.ERROR),
    ],
)
def test_kinds(text: str, kind: LineKind) -> None:
    said = read_line(text)
    assert said.kind is kind
    assert bool(said.error) is (kind is LineKind.ERROR)


def test_a_letter_without_a_value_is_an_error_beside_its_own_line() -> None:
    read = read_graph(graph("y = a x", "y = x"))
    assert "a" in read.lines[0].error and not read.lines[1].error
    assert read.errors() and read_graph(graph("y = a x", "a = 2")).errors() == {}


def test_two_values_for_a_letter_and_values_in_a_ring_are_errors() -> None:
    assert read_graph(graph("a = 1", "a = 2")).errors()
    assert read_graph(graph("a = b", "b = a")).errors()


def test_a_value_may_use_others_in_any_order() -> None:
    read = read_graph(graph("y = c", "c = 2b", "b = a + 1", "a = 2"))
    assert not read.errors()
    assert read.values["c"] == pytest.approx(6)


# What is drawn


def test_a_curve_goes_through_its_points() -> None:
    (one,) = drawn("y = x^2 - 2")
    found = points(one)
    assert len(found) > 50
    assert all(y == pytest.approx(x * x - 2, abs=1e-3) for x, y in found)
    assert any(abs(x) < 0.05 and abs(y + 2) < 0.05 for x, y in found)


def test_a_circle_is_round_and_closed() -> None:
    (one,) = drawn("x^2 + y^2 = 9")
    assert all(math.hypot(x, y) == pytest.approx(3, abs=0.02) for x, y in points(one))
    angles = sorted(math.atan2(y, x) for x, y in points(one))
    assert max(b - a for a, b in pairwise(angles)) < 0.2


def test_the_corners_of_an_implicit_curve_are_sharp() -> None:
    (one,) = drawn("|x| + |y| = 4")
    assert max(x for x, _ in points(one)) == pytest.approx(4, abs=0.03)


@pytest.mark.parametrize("text", ["y = 1/x", "y = tan(x)", "y = floor(x)"])
def test_a_jump_is_not_joined(text: str) -> None:
    (one,) = drawn(text)
    assert len(one.paths) >= 2
    for path in one.paths:
        for (_, a), (_, b) in pairwise(path):
            assert not (a > 5 and b < -5) and not (a < -5 and b > 5)


def test_part_of_a_line() -> None:
    (one,) = drawn("y = x {0 < x < 3}")
    xs = [x for x, _ in points(one)]
    assert min(xs) == pytest.approx(0, abs=0.02) and max(xs) == pytest.approx(3, abs=0.02)


def test_points_and_lines_with_letters() -> None:
    first, second = drawn("(a, 2a), (0, 0)", "x = a", "a = 1.5")
    assert first.points == ((1.5, 3.0), (0.0, 0.0))
    assert {x for x, _ in points(second)} == {1.5}


def test_hidden_lines_errors_and_values_draw_nothing() -> None:
    g = Graph((GraphLine("y = x", hidden=True), GraphLine("y = ("), GraphLine("a = 2")))
    assert not draw(g, read_graph(g), View(), 800, 600)


def test_a_wild_curve_takes_a_moment_not_minutes() -> None:
    began = time.perf_counter()
    drawn("y = sin(1/x)", "sin(x y) = cos(x^2 + y)", "y = tan(50 x)")
    assert time.perf_counter() - began < 5


# The view


def test_moving_and_zooming() -> None:
    view = View(-8, 8, -6, 6)
    assert view.moved(0.5, 0) == View(0, 16, -6, 6)
    zoomed = view.zoomed(0.5, (0.0, 0.0))  # towards the bottom left corner
    assert (zoomed.x_min, zoomed.y_min) == (-8, -6) and zoomed.width == 8
    fitted = view.fitted(1600, 600)
    assert fitted.y_min == -6 and fitted.width / fitted.height == pytest.approx(1600 / 600)


def test_it_never_zooms_out_of_reach() -> None:
    view = View()
    for _ in range(400):
        view = view.zoomed(1.25).tidy()
    assert view.usable()
    for _ in range(800):
        view = view.zoomed(0.8).tidy()
    assert view.usable()


def test_ticks_are_round_numbers() -> None:
    found = ticks(-8, 8, 800)
    assert 0 in found.numbers or -2 in found.numbers
    assert all(n == round(n, 6) for n in found.numbers) and len(found.numbers) < 12


# Sliders


def test_a_slider_moves_in_round_steps_and_stays_inside() -> None:
    assert slider_step(-5, 5) == pytest.approx(0.1)
    assert slider_value(1.23456, -5, 5) == pytest.approx(1.2)
    assert slider_value(99, -5, 5) == 5


# Lines


def test_new_lines_take_the_next_colour() -> None:
    g = Graph()
    for text in ("y = x", "y = 2x", "y = 3x"):
        g = g.with_new_line(text=text)
    assert [line.colour for line in g.lines] == ["blue", "green", "yellow"]
    assert g.without_line(1).with_new_line().lines[-1].colour == "green"  # free again


# Stored


def test_stored_and_read_again_it_is_the_same() -> None:
    g = Graph(
        (
            GraphLine("y = a x", "green", LineStyle.DASHED),
            GraphLine("a = 2", low=-1, high=4),
            GraphLine("y = (", "red", LineStyle.DOTTED, hidden=True),
        ),
        View(-1, 2, 0, 9),
        "time",
        "",
        False,
    )
    assert Graph.from_json(g.to_json()) == g


@pytest.mark.parametrize(
    "source",
    [
        "",
        "nonsense",
        "[]",
        "null",
        "{}",
        '{"lines": 3}',
        '{"lines": [3, null, {"text": 5}]}',
        '{"view": [1, 1, 1, 1]}',
        '{"view": ["a", null]}',
        '{"view": [NaN, 1, 2, 3], "lines": [{"text": "y = x", "colour": "pink"}]}',
        '{"labels": "x"}',
    ],
)
def test_a_damaged_source_still_opens(source: str) -> None:
    g = Graph.from_json(source)
    assert g.view.usable()
    draw(g, read_graph(g), g.view, 300, 200)


def test_too_many_lines_are_cut() -> None:
    source = json.dumps({"lines": [{"text": "y = x"}] * (MAX_LINES + 40)})
    assert len(Graph.from_json(source).lines) == MAX_LINES


def test_what_a_screen_reader_says() -> None:
    assert description(graph("y = x^2", "(1, 2)")) == "Graph of y = x^2 and (1, 2)"
    assert description(Graph())
