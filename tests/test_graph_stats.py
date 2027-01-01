"""The distributions and the curves of best fit of the graph sketcher (task 10.4): their
numbers against published tables, what is said when there is none, old graphs, storing them
and LaTeX. No window."""

# ruff: noqa: RUF001

from __future__ import annotations

import math
import time
from dataclasses import replace
from fractions import Fraction

import pytest

from notes_helper.core import clipboard, graph_stats
from notes_helper.core.graph import (
    MAX_LINES,
    FitCurve,
    FitLabel,
    Graph,
    GraphLine,
    LineKind,
    LineStyle,
    Shade,
    ShadeValue,
    View,
    draw,
    read_graph,
    read_line,
)
from notes_helper.core.graph_chance import (
    PRESET_LINES,
    PRESETS,
    Preset,
    all_bars,
    bars,
    shown,
    with_distribution,
)
from notes_helper.core.graph_expr import parse, to_latex, to_text
from notes_helper.core.graph_fit import best_fit, equation, r_squared, text
from notes_helper.core.graph_shade import description, notes, shades, value_label
from notes_helper.core.graph_tikz import from_tikz, to_tikz
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Tree

R2 = FitLabel.R_SQUARED
QUADRATIC, EXPONENTIAL = FitCurve.QUADRATIC, FitCurve.EXPONENTIAL
AREA = Shade(None, ShadeValue.AREA)
INF = math.inf


def graph_of(*lines: str | GraphLine, view: View | None = None) -> Graph:
    made = tuple(line if isinstance(line, GraphLine) else GraphLine(line) for line in lines)
    return Graph(made, view or View())


def note(*lines: str | GraphLine) -> str:
    graph = graph_of(*lines)
    return notes(graph, read_graph(graph)).get(0, "")


def label(*lines: str | GraphLine) -> str:
    graph = graph_of(*lines)
    return text(shown(graph, read_graph(graph), 0))


# The numbers


@pytest.mark.parametrize(
    ("name", "values", "low", "high", "found"),
    [  # as printed in the tables of statistics books
        ("binomial", (10, 0.5), 0, 3, 0.1719),
        ("binomial", (10, 0.5), 0, 10, 1),
        ("binomial", (20, 0.3), 0, 5, 0.4164),
        ("binomial", (5, 0.1), 0, 0, 0.5905),
        ("binomial", (5, 0.1), 5, INF, 0.0000),
        ("poisson", (4,), 0, 2, 0.2381),
        ("poisson", (4,), 0, 0, 0.0183),
        ("poisson", (10,), 0, 15, 0.9513),
        ("poisson", (0.5,), 2, INF, 0.0902),
        ("tdist", (1,), 6.314, INF, 0.05),
        ("tdist", (5,), -2.571, 2.571, 0.95),
        ("tdist", (30,), -INF, 2.457, 0.99),
        ("tdist", (5,), -INF, INF, 1),
        ("tdist", (5,), -INF, 0, 0.5),
        ("chi2", (1,), 3.841, INF, 0.05),
        ("chi2", (4,), 9.488, INF, 0.05),
        ("chi2", (10,), -INF, 3.940, 0.05),
        ("chi2", (100,), 124.342, INF, 0.05),
        ("chi2", (4,), -3, 0, 0),
        ("chi2", (4,), -INF, INF, 1),
    ],
)
def test_published_tables(
    name: str, values: tuple[float, ...], low: float, high: float, found: float
) -> None:
    assert graph_stats.between(name, values, low, high) == pytest.approx(found, abs=6e-5)


def test_the_normal_curve_past_one_limit() -> None:
    assert graph_stats.normal_between(0, 1, 1.96, INF) == pytest.approx(0.025, abs=1e-5)
    assert graph_stats.normal_between(0, 1, -INF, 1.645) == pytest.approx(0.95, abs=1e-4)
    assert graph_stats.normal_between(100, 15, -INF, INF) == 1


@pytest.mark.parametrize(("name", "values"), [("tdist", (3,)), ("chi2", (4,)), ("chi2", (7.5,))])
def test_an_area_is_that_under_its_curve(name: str, values: tuple[float, ...]) -> None:
    curve = graph_stats.height(name, values)
    steps = 20_000
    wide = (3.0 - 0.5) / steps
    summed = math.fsum(curve(0.5 + (k + 0.5) * wide) for k in range(steps)) * wide
    assert graph_stats.between(name, values, 0.5, 3.0) == pytest.approx(summed, abs=1e-9)


def test_bars_against_exact_fractions() -> None:
    p = Fraction(3, 10)
    exact = [math.comb(12, k) * p**k * (1 - p) ** (12 - k) for k in range(13)]
    assert graph_stats.masses("binomial", (12.0, 0.3)) == pytest.approx(
        [float(one) for one in exact], rel=1e-12
    )
    assert graph_stats.masses("binomial", (3.0, 0.0)) == (1, 0, 0, 0)
    assert graph_stats.masses("binomial", (3.0, 1.0)) == (0, 0, 0, 1)
    assert graph_stats.masses("binomial", (1.0, 0.25)) == pytest.approx((0.75, 0.25))


@pytest.mark.parametrize(
    ("name", "values"),
    [
        ("binomial", (1000.0, 0.3)),
        ("binomial", (1000.0, 1e-9)),
        ("poisson", (1000.0,)),
        ("poisson", (1e-9,)),
    ],
)
def test_the_largest_neither_overflow_nor_are_slow(name: str, values: tuple[float, ...]) -> None:
    graph_stats.masses.cache_clear()
    begun = time.perf_counter()
    found = graph_stats.masses(name, values)
    taken = time.perf_counter() - begun
    assert math.fsum(found) == pytest.approx(1, abs=1e-9)
    assert all(0 <= one <= 1 for one in found) and taken < 0.05


def test_the_curves_of_many_degrees_of_freedom() -> None:
    for name in ("tdist", "chi2"):
        curve = graph_stats.height(name, (1000.0,))
        middle, spread = graph_stats.spread(name, (1000.0,))
        assert 0 < curve(middle) < 1 and math.isfinite(spread)
        assert graph_stats.between(name, (1000.0,), middle - spread, middle + spread) == (
            pytest.approx(0.683, abs=0.01)
        )


# A line


@pytest.mark.parametrize(
    ("typed", "kind"),
    [
        ("y = binomial(10, 0.5)", LineKind.BARS),
        ("poisson(4)", LineKind.BARS),
        ("f(x) = poisson(4) {x > 2}", LineKind.BARS),
        ("y = tdist(5)", LineKind.CURVE),
        ("y = 2 chi2(4) + 1", LineKind.CURVE),
        ("y < tdist(5)", LineKind.REGION),
        ("t(5) = 3", LineKind.ERROR),
    ],
)
def test_what_a_line_is(typed: str, kind: LineKind) -> None:
    assert read_line(typed).kind is kind


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("y = 2binomial(4, 0.5)", "stands alone"),
        ("y = poisson(2) + poisson(3)", "stands alone"),
        ("y < poisson(3)", "stands alone"),
        ("x = poisson(3)", "stands alone"),
        ("y = binomial(4)", "needs two values"),
        ("y = poisson(1, 2)", "needs one value"),
        ("y = tdist()", "needs one value"),
        ("y = chi2(x)", "x"),
    ],
)
def test_wrongly_typed_it_says_what_is_needed(typed: str, said: str) -> None:
    assert said in read_line(typed).error


@pytest.mark.parametrize("source", ["binomial(n, p)", "poisson(m)", "2tdist(v) + 1", "chi2(4)"])
def test_it_is_written_as_it_is_typed(source: str) -> None:
    assert to_text(parse(source)).replace(" ", "") == source.replace(" ", "")


def test_its_name_is_upright() -> None:
    assert r"\operatorname{tdist}" in to_latex(parse("tdist(v)"))
    assert r"\mathrm{chi2}" in to_latex(parse("chi2(v)"))


@pytest.mark.parametrize(
    ("line", "said"),
    [
        ("y = binomial(2.5, 0.5)", "Not drawn: n must be a whole number from 1 to 1000"),
        ("y = binomial(0, 0.5)", "Not drawn: n must be a whole number from 1 to 1000"),
        ("y = binomial(1001, 0.5)", "Not drawn: n must be a whole number from 1 to 1000"),
        ("y = binomial(5, 1.1)", "Not drawn: p must be from 0 to 1"),
        ("y = poisson(0)", "Not drawn: the mean must be above 0"),
        ("y = tdist(0)", "Not drawn: the degrees of freedom must be above 0"),
        ("y = chi2(2000)", "Not drawn: the degrees of freedom can be 1000 at most"),
        ("y = 2chi2(-1)", "Not drawn: the degrees of freedom must be above 0"),
        ("y = normal(0, 0)", "Not drawn: the standard deviation must be above 0"),
        ("y = tdist(5) {x < y}", "No probability: the limits must be numbers for x"),
        ("y = tdist(5) {3 < x < 1}", "No probability: nothing is between the limits"),
        ("y = tdist(5)", ""),
    ],
)
def test_it_says_why(line: str, said: str) -> None:
    assert note(line).startswith(said) and bool(note(line)) is bool(said)


def test_it_names_the_slider_that_is_wrong() -> None:
    assert note("y = poisson(a)", "a = -1") == "Not drawn: mean a must be above 0"
    assert note("y = binomial(k, q)", "k = 2.5", "q = 1").startswith("Not drawn: k must")
    assert note("y = binomial(k, q)", "k = 2", "q = 3").startswith("Not drawn: q must")


@pytest.mark.parametrize("line", ["y = binomial(5, 3)", "y = tdist(-1)", "y = chi2(0)"])
def test_what_cannot_be_draws_nothing(line: str) -> None:
    graph = graph_of(line)
    read = read_graph(graph)
    assert not bars(graph, read, graph.view)
    assert not any(one.paths for one in draw(graph, read, graph.view, 800, 600))


# A part


@pytest.mark.parametrize(
    ("line", "said"),
    [
        ("y = binomial(10, 0.5) {4 <= x <= 6}", "P(4 ≤ x ≤ 6) = 0.65625"),
        ("y = binomial(10, 0.5) {4 < x < 6}", "P(4 < x < 6) ≈ 0.2461"),
        ("y = binomial(10, 0.5) {4 < x <= 6}", "P(4 < x ≤ 6) ≈ 0.4512"),
        ("y = binomial(10, 0.5) {3.5 < x < 6.5}", "P(3.5 < x < 6.5) = 0.65625"),
        ("y = binomial(10, 0.5) {x = 5}", ""),
        ("y = binomial(10, 0.5) {5 <= x <= 5}", "P(5 ≤ x ≤ 5) ≈ 0.2461"),
        ("y = binomial(10, 0.5) {4 < x < 5}", "P(4 < x < 5) = 0"),
        ("y = binomial(10, 0.5) {x >= 0}", "P(x ≥ 0) = 1"),
        ("y = binomial(10, 0.5) {x > 10}", "P(x > 10) = 0"),
        ("y = binomial(3, 1) {x >= 3}", "P(x ≥ 3) = 1"),
        ("y = binomial(1000, 0.5) {x < 50}", "P(x < 50) < 0.000001"),
        ("y = poisson(4) {x <= 2}", "P(x ≤ 2) ≈ 0.2381"),
        ("y = poisson(4) {x > 2}", "P(x > 2) ≈ 0.7619"),
        ("y = poisson(4) {x < 1000}", "P(x < 1000) > 0.999999"),
        ("y = tdist(5) {x >= 2}", "P(x ≥ 2) ≈ 0.05097"),
        ("y = tdist(5) {x < 0}", "P(x < 0) = 0.5"),
        ("y = tdist(5) {-2.571 < x < 2.571}", "P(−2.571 < x < 2.571) ≈ 0.95"),
        ("y = chi2(4) {x > 9.488}", "P(x > 9.488) ≈ 0.04999"),
        ("y = chi2(4) {x < -1}", "P(x < −1) = 0"),
        ("y = chi2(4) {x > 1} {x < 3}", "P(x > 1, x < 3) ≈ 0.352"),
        ("y = tdist(5)", ""),
        ("y = 2tdist(5) {0 < x < 1}", ""),
    ],
)
def test_the_probability_of_a_part(line: str, said: str) -> None:
    assert label(line) == said


def test_limits_on_sliders() -> None:
    assert label("y = poisson(m) {a < x <= 2a}", "m = 4", "a = 2").startswith("P(a < x ≤ 2a) ≈")
    # A slider's 0.1 + 0.2 is not quite 0.3, and its 3 need not be quite 3.
    near = label("y = poisson(4) {x <= a}", "a = 2.9999999999999996")
    assert near.endswith(label("y = poisson(4) {x <= 3}").rpartition(" ")[2])


def test_the_number_can_be_off_and_what_is_hidden_has_none() -> None:
    part = "y = poisson(4) {x <= 2}"
    assert label(GraphLine(part, number=False)) == label(GraphLine(part, hidden=True)) == ""
    assert note(GraphLine("y = tdist(5) {x < y}", number=False)) == ""


def test_the_whole_is_drawn_and_only_the_part_chosen() -> None:
    graph = graph_of("y = binomial(4, 0.5) {1 <= x <= 2}", view=View(-1, 5, -0.1, 0.5))
    read = read_graph(graph)
    found = all_bars(graph.lines[0], read.lines[0], read.values)
    assert [bar.at for bar in found] == [0, 1, 2, 3, 4]
    assert [bar.height for bar in found] == pytest.approx([1 / 16, 1 / 4, 3 / 8, 1 / 4, 1 / 16])
    assert [bar.chosen for bar in found] == [False, True, True, False, False]
    assert draw(graph, read, graph.view, 800, 600) == ()
    graph = graph_of("y = tdist(5) {x > 1}", view=View(-4, 4, -0.1, 0.5))
    read = read_graph(graph)
    (curve,) = draw(graph, read, graph.view, 800, 600)
    xs = [x for path in curve.paths for x, _ in path]
    assert min(xs) <= -4 and max(xs) >= 4
    (area,) = shades(graph, read, graph.view, 800, 600)
    assert min(x for part in area.parts for x, *_ in part) == pytest.approx(1, abs=0.02)


def test_only_the_bars_in_view_are_painted() -> None:
    graph = graph_of("y = binomial(1000, 0.3)", view=View(290, 310, -0.01, 0.05))
    (one,) = bars(graph, read_graph(graph), graph.view)
    assert (one.bars[0].at, one.bars[-1].at) == (290, 310)
    away = replace(graph, view=View(-30, -10, -1, 1))
    assert bars(away, read_graph(away), away.view) == ()


def test_a_distribution_in_a_formula_is_a_curve_like_any_other() -> None:
    graph = graph_of(GraphLine("y = 2tdist(5) {0 < x < 1}", shade=AREA))
    read = read_graph(graph)
    (curve,) = draw(graph, read, graph.view, 800, 600)
    assert min(x for path in curve.paths for x, _ in path) >= 0  # its part cuts it
    found = value_label(graph, read, 0)
    area = 2 * graph_stats.between("tdist", (5,), 0, 1)
    assert found is not None and float(found[1].split()[-1]) == pytest.approx(area, abs=1e-4)


def test_the_normal_curve_stays_as_it_was_but_for_one_limit() -> None:
    graph = graph_of(GraphLine("y = normal(0, 1) {x > 1}", shade=AREA))
    read = read_graph(graph)
    assert value_label(graph, read, 0) == ("Area", "≈ 0.1587")
    (curve,) = draw(graph, read, graph.view, 800, 600)
    assert min(x for path in curve.paths for x, _ in path) >= 1
    assert "No area" in note(GraphLine("y = 2normal(0, 1) {x > 1}", shade=AREA))
    assert "No area" in note(GraphLine("y = normal(0, 1)", shade=AREA))


def test_read_aloud() -> None:
    assert description(graph_of("y = binomial(10, 0.5) {4 <= x <= 6}")) == (
        "Graph of bars of binomial(10, 0.5), probability of 4 <= x <= 6, 0.65625"
    )
    assert description(graph_of("y = tdist(5) {x >= 2}")) == (
        "Graph of tdist(5), probability of x >= 2, about 0.05097"
    )
    assert "less than 0.000001" in description(graph_of("y = poisson(900) {x < 3}"))
    fit = graph_of(GraphLine("(0, 1), (1, 2), (2, 5)", fit=R2, fit_curve=QUADRATIC))
    assert "best fit y = x² + 1" in description(fit)


# Adding one


@pytest.mark.parametrize("preset", PRESETS, ids=lambda preset: preset.title)
def test_adding_one(preset: Preset) -> None:
    graph, at = with_distribution(graph_of(""), preset)
    read = read_graph(graph)
    assert at == 0 and not read.errors() and not notes(graph, read)
    assert len(graph.lines) == 1 + len(preset.sliders) <= PRESET_LINES
    assert graph.lines[0].text == f"y = {preset.sample()}"
    found = bars(graph, read, graph.view)
    drawn = draw(graph, read, graph.view, 800, 600)
    top = max(
        [bar.height for one in found for bar in one.bars]
        + [y for one in drawn for path in one.paths for _, y in path]
    )
    assert graph.view.y_min < 0 < 0.6 * graph.view.y_max < top < graph.view.y_max
    for index, _ in enumerate(preset.sliders, 1):  # no end of a slider is wrong
        line = graph.lines[index]
        name = line.text.partition(" =")[0]
        for end in (line.low, line.high):
            lines = list(graph.lines)
            lines[index] = replace(line, text=f"{name} = {end}")
            moved = replace(graph, lines=tuple(lines))
            assert not notes(moved, read_graph(moved)), (name, end)
    again, second = with_distribution(graph, preset)
    assert second == len(graph.lines) and not read_graph(again).errors()
    assert "_1" in again.lines[second].text
    assert again.lines[second].colour != graph.lines[0].colour


# Graphs from before


def test_letters_of_an_old_graph_keep_their_meaning() -> None:
    old = graph_of("y = poisson(3)", "p = 1", "o = 1", "i = 1", "s = 1", "n = 2")
    read = read_graph(old)
    assert read.lines[0].kind is LineKind.CURVE and not read.errors()
    (curve,) = draw(old, read, old.view, 800, 600)
    assert {y for path in curve.paths for _, y in path} == {6.0}
    assert from_tikz(to_tikz(old), old).graph == old
    # With a letter missing it could not have been drawn: it is the distribution.
    assert read_graph(graph_of("y = poisson(n)", "n = 2")).lines[0].kind is LineKind.BARS
    assert read_graph(graph_of("y = t(5)", "t = 2")).lines[0].kind is LineKind.CURVE


def test_what_is_stored_for_an_old_graph_does_not_change() -> None:
    graph = graph_of(GraphLine("(0, 1), (1, 3)", fit=R2), "y = normal(0, 1)")
    stored = graph.to_json()
    assert "curve" not in stored and "number" not in stored
    assert Graph.from_json(stored) == graph


# Curves of best fit

# NIST's reference data for a quadratic: the readings of a load cell for 20 loads, twice
# fmt: off
PONTIUS = (
    0.11019, 0.21956, 0.32949, 0.43899, 0.54803, 0.65694, 0.76562, 0.87487, 0.98292, 1.09146,
    1.20001, 1.30822, 1.41599, 1.52399, 1.63194, 1.73947, 1.84646, 1.95392, 2.06128, 2.16844,
    0.11052, 0.22018, 0.32939, 0.43886, 0.54798, 0.65739, 0.76596, 0.87474, 0.98300, 1.09150,
    1.20004, 1.30818, 1.41613, 1.52408, 1.63159, 1.73965, 1.84696, 1.95445, 2.06177, 2.16829,
)
# fmt: on


def test_a_published_quadratic() -> None:
    points = tuple((150_000.0 * (i % 20 + 1), y) for i, y in enumerate(PONTIUS))
    fit = best_fit(points, QUADRATIC)
    assert fit.start == pytest.approx(0.673565789473684e-03, rel=1e-9)
    assert fit.slope == pytest.approx(0.732059160401003e-06, rel=1e-11)
    assert fit.square == pytest.approx(-0.316081871345029e-14, rel=1e-9)
    assert fit.r2 == pytest.approx(0.999999900178537, abs=1e-14)


@pytest.mark.parametrize(
    ("points", "curve", "line", "squared"),
    [
        (((0, 1), (1, 0), (2, 1)), QUADRATIC, "y = x² − 2x + 1", "r² = 1"),
        (((0, 0), (1, 1), (2, 4)), QUADRATIC, "y = x²", "r² = 1"),
        (((0, 0), (1, 0), (2, -2)), QUADRATIC, "y = −x² + x", "r² = 1"),
        (((0, 1), (1, 3), (2, 5)), QUADRATIC, "y = 2x + 1", "r² = 1"),
        (((0, 4), (1, 4), (2, 4)), QUADRATIC, "y = 4", ""),
        (((0, 0), (1, 1), (2, 0), (3, 1)), QUADRATIC, "y = 0.2x + 0.2", "r² = 0.2"),
        (((0, 3), (1, 6), (2, 12)), EXPONENTIAL, "y ≈ 3e^(0.6931x)", "r² = 1"),
        (((0, 1), (2, math.exp(-2))), EXPONENTIAL, "y = e^(−x)", "r² = 1"),
        (((0, 4), (1, 4)), EXPONENTIAL, "y = 4", ""),
        (((2000, 5), (2001, 10)), EXPONENTIAL, "y ≈ e^(0.6931x − 1385)", "r² = 1"),
    ],
)
def test_a_fit_in_short_numbers(
    points: tuple[tuple[float, float], ...], curve: FitCurve, line: str, squared: str
) -> None:
    fit = best_fit(points, curve)
    assert (text(equation(fit)), text(r_squared(fit))) == (line, squared)


@pytest.mark.parametrize(
    ("points", "curve", "said"),
    [
        ("(0, 1), (1, 2)", QUADRATIC, "No quadratic: it needs three or more points with"),
        ("(0, 1), (1, 2), (1, 3)", QUADRATIC, "No quadratic: it needs three or more points with"),
        ("(0, 1), (1, 0), (2, 3)", EXPONENTIAL, "No exponential curve: every y must be above 0"),
        ("(0, 1), (1, -2)", EXPONENTIAL, "No exponential curve: every y must be above 0"),
        ("(0, 1)", EXPONENTIAL, "No exponential curve: it needs two or more points"),
        ("(2, 1), (2, 3)", EXPONENTIAL, "No exponential curve: every point is at x"),
    ],
)
def test_it_says_why_there_is_no_curve(points: str, curve: FitCurve, said: str) -> None:
    line = GraphLine(points, fit=R2, fit_curve=curve)
    assert note(line).startswith(said)
    graph = Graph((line,))
    assert all(not one.paths for one in draw(graph, read_graph(graph), graph.view, 800, 600))


def test_a_fit_follows_the_points() -> None:
    def line(curve: FitCurve, last: float) -> float:
        graph = graph_of(
            GraphLine("(0, 1), (1, 2), (2, a)", fit=R2, fit_curve=curve), f"a = {last}"
        )
        (drawn, *_) = draw(graph, read_graph(graph), graph.view, 800, 600)
        return min((abs(x - 2), y) for path in drawn.paths for x, y in path)[1]

    for curve in (QUADRATIC, EXPONENTIAL):
        assert line(curve, 5) > line(curve, 4) > line(curve, 3)
    assert line(QUADRATIC, 5) == pytest.approx(5, abs=0.1)


# Storing it, and LaTeX

BALL = "(0, 1.1), (0.5, 5.9), (1, 8.3), (1.5, 8.2), (2, 5.5), (2.5, 0.6)"
GRAPHS = [with_distribution(Graph(), preset)[0] for preset in PRESETS] + [
    graph_of(
        "y = binomial(n, p) {1 <= x <= 3}",
        "n = 4",
        "p = 0.5",
        GraphLine("y = tdist(3) {x >= 2}", "yellow", LineStyle.DASHED),
        GraphLine("y = chi2(4) {x >= 9}", "red", LineStyle.DOTTED),
        view=View(-3.5, 12, -0.05, 0.45),
    ),
    graph_of(
        GraphLine("y = poisson(4)", "green", number=False),
        GraphLine("y = poisson(3) {x < 2}", "red", number=False),
        GraphLine("y = tdist(5) {x < 1}", number=False),
        GraphLine("y = poisson(5)", "green", hidden=True, number=False),
        GraphLine("y = tdist(-2) {x < 1}", "yellow", LineStyle.DASHED, number=False),
    ),
    graph_of(
        GraphLine("y = 2tdist(v) + 1 {0 < x < 3}", shade=AREA),
        "v = 3",
        GraphLine("y = x", shade=Shade(0)),
        "y = chi2(v) + x",
        GraphLine("y < tdist(3)", "green"),
        GraphLine("y = tdist(3)", "red", shade=AREA),
        GraphLine("y = binomial(3, 0.5)", shade=AREA),
        GraphLine("y = 0.1", shade=Shade(5)),
    ),
    graph_of("y = chi2(1)", "y = chi2(2)", "y = chi2(1000)", "y = tdist(σ)", "σ = 2"),
    graph_of(
        GraphLine(BALL, style=LineStyle.DASHED, fit=R2, fit_curve=QUADRATIC),
        GraphLine("(0, 1), (1, 3), (2, 9)", "red", fit=R2, fit_curve=EXPONENTIAL),
        GraphLine("(0, 1), (1, a)", "green", fit=FitLabel.NONE, fit_curve=EXPONENTIAL),
        "a = 1",
        GraphLine("(0, 1)", "yellow", fit=FitLabel.EQUATION, fit_curve=QUADRATIC),
        GraphLine("(0, 1), (1, 2)", hidden=True, fit=R2, fit_curve=EXPONENTIAL),
    ),
]


@pytest.mark.parametrize("graph", GRAPHS)
def test_lines_latex_lines_and_storing_lose_nothing(graph: Graph) -> None:
    assert Graph.from_json(graph.to_json()) == graph
    source = to_tikz(graph)
    assert from_tikz(source, graph).problems == ()
    assert from_tikz(source, graph).graph == graph
    alone = from_tikz(source)  # and with nothing to compare it with
    assert alone.problems == ()

    def looks(one: Graph) -> set[tuple[object, ...]]:
        return {
            (replace(line, text=line.text.replace(" ", ""), shade=None, low=0, high=0),)
            for line in one.lines
            if read_line(line.text).drawn()
        }

    assert looks(alone.graph) == looks(graph)


def test_it_is_code_that_pgfplots_draws() -> None:
    source = to_tikz(graph_of("y = binomial(4, 0.5) {x <= 1}", view=View(-1, 5, -0.1, 0.5)))
    assert "ybar interval, bar interval width=0.8" in source
    assert "(-0.5,0.0625) (0.5,0.25) (1.5,0.375)" in source
    assert "  % distribution: y = binomial(4, 0.5) {x <= 1}" in source
    assert "binomial" not in source.replace("% distribution: y = binomial", "")
    source = to_tikz(graph_of("y = tdist(5)", "y = chi2(4)", GraphLine(BALL, fit=R2)))
    for line in source.splitlines():  # TeX knows neither
        assert "%" in line or ("tdist" not in line and "chi2" not in line)


@pytest.mark.parametrize("name", ["tdist", "chi2"])
@pytest.mark.parametrize("v", [0.5, 1, 2, 4, 30, 1000])
def test_the_formula_in_the_code_is_the_curve(name: str, v: float) -> None:
    view = View(-3, 1200, -0.1, 1)
    source = to_tikz(graph_of(f"y = {name}({v})", view=view))
    plot = next(line for line in source.splitlines() if line.startswith(r"\addplot"))
    formula = plot.partition("{")[2].rpartition("}")[0]
    curve = graph_stats.height(name, (v,))
    asked = {"exp": math.exp, "ln": math.log, "__builtins__": {}}
    for x in (0.5, 1, 7, 40, 998, 1100):
        worked = eval(formula.replace("^", "**"), asked, {"x": x})
        assert worked == pytest.approx(curve(x), rel=1e-5, abs=1e-12)


def code(body: str) -> str:
    return "\\begin{tikzpicture}\n\\begin{axis}\n" + body + "\n\\end{axis}\n\\end{tikzpicture}"


BARS = r"\addplot[green, ybar interval, fill=green] coordinates {(-0.5,0.5) (0.5,0.5) (1.5,0)};"


@pytest.mark.parametrize(
    "body",
    [
        BARS,
        "% distribution: y = poisson(4)",
        BARS + "\n% distribution: y = x",
        r"\addplot[blue, only marks] coordinates {(0,0)};" + "\n% distribution: y = poisson(4)",
    ],
)
def test_code_that_does_not_fit_together_is_said(body: str) -> None:
    assert from_tikz(code(body)).problems


def test_what_the_comment_says_counts() -> None:
    read = from_tikz(code(BARS + "\n% distribution: y = poisson(4)"))
    assert read.problems == ()
    assert read.graph.lines == (GraphLine("y = poisson(4)", "green"),)
    read = from_tikz(code(r"\addplot[red, dashed] {x};" + "\n% distribution (no label): tdist(3)"))
    assert read.graph.lines == (GraphLine("tdist(3)", "red", LineStyle.DASHED, number=False),)


def test_a_copy_keeps_it() -> None:
    graph = GRAPHS[5]
    row = Node(1, 1, None, 0, NodeType.IMAGE, "", Style(), None, None, graph=graph.to_json())
    copied = clipboard.copy_rows(Tree([row]), [1], lambda _: None)
    assert copied is not None and Graph.from_json(copied.nodes[0].graph or "") == graph
    assert "probability of 1 <= x <= 3, 0.875" in clipboard.plain_text(copied)


def test_a_full_graph_still_reads_fast() -> None:
    lines = [f"y = binomial(1000, 0.{10 + k}) {{x > {k}}}" for k in range(MAX_LINES)]
    graph = graph_of(*lines)
    begun = time.perf_counter()
    notes(graph, read_graph(graph))
    bars(graph, read_graph(graph), graph.view)
    assert time.perf_counter() - begun < 0.5
