"""The complex plane of the graph sketcher (task 10.9): what each form of a number, a locus, a
region and some roots gives, checked against Python's own complex numbers; what a wrong line
says; the unit of the angles; and graphs kept through storing and LaTeX, the old ones too."""

from __future__ import annotations

import cmath
import json
import math
from collections.abc import Callable, Sequence
from dataclasses import replace
from itertools import pairwise

import pytest

from notes_helper.core import graph_complex as plane
from notes_helper.core import graph_region as region
from notes_helper.core.graph import (
    Graph,
    GraphLine,
    LineKind,
    LineStyle,
    Path,
    Read,
    View,
    places_of,
    read_graph,
)
from notes_helper.core.graph_angles import in_unit
from notes_helper.core.graph_shade import description
from notes_helper.core.graph_tikz import from_tikz, to_tikz

WIDTH, HEIGHT = 800.0, 600.0  # 50 px to a unit
VIEW = View()
type Test = Callable[[complex], bool]
type Value = Callable[[complex], float]


def graph(*lines: str, degrees: bool = False) -> Graph:
    return Graph(tuple(map(GraphLine, lines)), degrees=degrees).in_complex(True)


def read(*lines: str, degrees: bool = False) -> tuple[Read, ...]:
    return read_graph(graph(*lines, degrees=degrees)).lines


def value(*lines: str, degrees: bool = False) -> complex:
    """What the last line comes to."""
    said = read(*lines, degrees=degrees)[-1]
    assert said.kind is LineKind.NUMBER and not said.error, said.error
    assert said.argand is not None and said.argand.value is not None
    return said.argand.value


def label(*lines: str, degrees: bool = False) -> str:
    """The modulus and the argument beside the arrow of the last line."""
    shown = graph(*lines, degrees=degrees)
    shown = replace(shown, lines=(*shown.lines[:-1], replace(shown.lines[-1], polar=True)))
    arrow = plane.arrows(shown, read_graph(shown))[-1]
    return "".join(piece.text for piece in arrow.polar_row())


# Numbers


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (["z = 3 + 4i"], 3 + 4j),
        (["z = -3 + 4i"], -3 + 4j),
        (["z = -3 - 4i"], -3 - 4j),
        (["z = 3 - 4i"], 3 - 4j),
        (["z = 2"], 2 + 0j),
        (["z = -2"], -2 + 0j),
        (["z = 2i"], 2j),
        (["-2i"], -2j),
        (["0"], 0j),
        (["w = 2(cos(pi/3) + i sin(pi/3))"], cmath.rect(2, math.pi / 3)),
        (["2e^(i pi/3)"], cmath.rect(2, math.pi / 3)),
        (["e^(i pi) + 1"], 0j),
        (["(1 + i)/(1 - i)"], 1j),
        (["(1 + i)^5"], (1 + 1j) ** 5),
        (["(1 + i)^(-2)"], (1 + 1j) ** -2),
        (["sqrt(-4)"], 2j),
        (["z = 1 + 2i", "w = 3 - i", "z + w"], 4 + 1j),
        (["z = 1 + 2i", "w = 3 - i", "z - w"], -2 + 3j),
        (["z = 1 + 2i", "w = 3 - i", "z w"], 5 + 5j),
        (["z = 1 + 2i", "w = 3 - i", "z/w"], (1 + 2j) / (3 - 1j)),
        (["z = 1 + 2i", "conj(z)"], 1 - 2j),
        (["z = 1 + 2i", "z conj(z)"], 5 + 0j),
        (["a = 2", "b = -3", "z = a + b i"], 2 - 3j),
        (["t = pi/6", "z = 3e^(i t)"], cmath.rect(3, math.pi / 6)),
    ],
)  # fmt: skip
def test_the_point_of_each_form(lines: list[str], expected: complex) -> None:
    assert value(*lines) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize(
    ("text", "radians", "degrees"),
    [
        ("z = 1 + i", "|z| ≈ 1.414   arg\u2009z = π/4", "arg\u2009z = 45°"),
        ("z = -1 + i", "|z| ≈ 1.414   arg\u2009z = 3π/4", "arg\u2009z = 135°"),
        ("z = -1 - i", "|z| ≈ 1.414   arg\u2009z = \u22123π/4", "arg\u2009z = \u2212135°"),
        ("z = 1 - i", "|z| ≈ 1.414   arg\u2009z = \u2212π/4", "arg\u2009z = \u221245°"),
        ("z = 2", "|z| = 2   arg\u2009z = 0", "arg\u2009z = 0°"),
        ("z = -2", "|z| = 2   arg\u2009z = π", "arg\u2009z = 180°"),
        ("z = 2i", "|z| = 2   arg\u2009z = π/2", "arg\u2009z = 90°"),
        ("z = -2i", "|z| = 2   arg\u2009z = \u2212π/2", "arg\u2009z = \u221290°"),
        ("z = 3 + 4i", "|z| = 5   arg\u2009z ≈ 0.9273", "arg\u2009z ≈ 53.13°"),
    ],
)
def test_modulus_and_argument(text: str, radians: str, degrees: str) -> None:
    assert label(text) == radians
    assert label(text, degrees=True).endswith(f"   {degrees}")


def test_the_argument_is_above_minus_pi_and_up_to_pi() -> None:
    for turn in range(-35, 37):
        angle = turn * math.pi / 36
        assert plane.argument(cmath.rect(2, angle)) == pytest.approx(angle)
    assert plane.argument(complex(-2, -0.0)) == math.pi
    assert value("z = -1", "arg(z)") == pytest.approx(math.pi)
    assert value("z = (-1)^3", "arg(z)") == pytest.approx(math.pi)


def test_zero_has_no_argument() -> None:
    assert label("z = 0") == "|z| = 0"
    line = GraphLine("z = 0")
    said = read_graph(Graph((line,), complex=True)).lines[0]
    assert plane.note(line, said, VIEW, WIDTH, HEIGHT) == "0 has no argument"


def test_numbers_follow_a_slider_and_say_what_they_come_to() -> None:
    assert plane.result(read("a = 1", "a + 2i")[1]) == "= 1 + 2i"
    assert plane.result(read("a = 3", "a + 2i")[1]) == "= 3 + 2i"
    assert plane.result(read("z = 3 + 4i")[0]) == ""  # nothing to work out
    assert plane.result(read("2e^(i pi/3)")[0]) == "≈ 1 + 1.732i"


def test_angles_typed_in_degrees() -> None:
    assert value("w = 2(cos(60) + i sin(60))", degrees=True) == pytest.approx(
        cmath.rect(2, math.pi / 3)
    )
    assert value("z = -1 + i", "arg(z)", degrees=True) == pytest.approx(135)


# Loci


LOCI: list[tuple[str, Value, Sequence[complex], Sequence[complex]]] = [
    # text, what is 0 on it, places on it, places that are not
    ("|z - 2| = 3", lambda z: abs(z - 2) - 3, [5, -1, 2 + 3j, 2 - 3j], [2, 5.5, 0]),
    ("|z - 1 - i| = 2", lambda z: abs(z - 1 - 1j) - 2, [3 + 1j, 1 - 1j], [1 + 1j, 0]),
    ("|z - 2| = |z + 2i|", lambda z: abs(z - 2) - abs(z + 2j), [0, 2 - 2j, -3 + 3j], [2, 1 + 1j]),
    ("|z| = 2|z - 3|", lambda z: abs(z) - 2 * abs(z - 3), [2, 6, 4 + 2j], [3, 0, 4]),
    ("2|z - 3| = |z|", lambda z: abs(z) - 2 * abs(z - 3), [2, 6, 4 - 2j], [3, 0, 4]),
    ("Re(z) = 2", lambda z: z.real - 2, [2, 2 + 5j, 2 - 5j], [0, 2j]),
    ("Im(z) = 1", lambda z: z.imag - 1, [1j, 7 + 1j, -7 + 1j], [0, 1]),
    ("|z| + |z - 2| = 5", lambda z: abs(z) + abs(z - 2) - 5, [3.5, -1.5], [1, 4]),
    ("z conj(z) = 4", lambda z: abs(z) - 2, [2, -2j], [0, 1]),
    ("arg(z - 1) = pi/4", lambda z: cmath.phase(z - 1) - math.pi / 4, [2 + 1j, 5 + 4j], [-1j, 0]),
    ("arg(z + i) = -3pi/4", lambda z: cmath.phase(z + 1j) + 3 * math.pi / 4,
     [-1 - 2j], [1, 1 - 1j]),
    ("arg(z) = pi", lambda z: abs(cmath.phase(z)) - math.pi, [-1, -7], [1, 7, 1j]),
    ("arg((z - 2)/(z + 2)) = pi/3", lambda z: cmath.phase((z - 2) / (z + 2)) - math.pi / 3,
     [1j * math.sqrt(12)], [-1j * math.sqrt(12), 0, 5]),
    ("arg((z - 2)/(z + 2)) = -pi/2", lambda z: cmath.phase((z - 2) / (z + 2)) + math.pi / 2,
     [-2j], [2j, 0]),
]  # fmt: skip


def paths(shown: Graph, view: View = VIEW) -> tuple[Path, ...]:
    found = read_graph(shown)
    assert not found.errors()
    return tuple(p for one in region.drawn(shown, found, view, WIDTH, HEIGHT) for p in one.paths)


def away(place: complex, drawn: Sequence[Path]) -> float:
    """How far ``place`` is from what is drawn."""
    nearest = math.inf
    for path in drawn:
        for a, b in pairwise(complex(*p) for p in path):
            way = b - a
            share = ((place - a) * way.conjugate()).real / abs(way) ** 2 if way else 0.0
            nearest = min(nearest, abs(place - a - way * min(max(share, 0.0), 1.0)))
    return nearest


@pytest.mark.parametrize(("text", "zero", "on", "off"), LOCI, ids=[one[0] for one in LOCI])
def test_a_locus(text: str, zero: Value, on: Sequence[complex], off: Sequence[complex]) -> None:
    drawn = paths(graph(text))
    assert drawn
    for place in on:
        assert away(place, drawn) < 0.01, place
    for place in off:
        assert away(place, drawn) > 0.3, place
    ends = {ring for one in plane.marks(graph(text), read_graph(graph(text))) for ring in one.rings}
    places = [complex(*p) for path in drawn for p in path]
    places = [p for p in places if all(abs(p - end) > 1e-9 for end in ends)]
    assert places and max(abs(zero(p)) for p in places) < 0.02


@pytest.mark.parametrize(
    ("text", "rings", "dots"),
    [
        ("arg(z - 1) = pi/4", {1}, set()),
        ("arg((z - 2)/(z + 2)) = pi/3", {2, -2}, set()),
        ("|z - 2| = 3", set(), {2}),
        ("|z - 2| = |z + 2i|", set(), {2, -2j}),
        ("0 < arg(z) < pi/4", {0}, set()),
        ("|z| < 2", set(), set()),
    ],
)
def test_open_ends_and_centres(text: str, rings: set[complex], dots: set[complex]) -> None:
    shown = graph(text)
    marks = plane.marks(shown, read_graph(shown))
    assert {p for one in marks for p in one.rings} == rings
    assert {p for one in marks for p in one.dots} == dots


def test_lines_in_x_and_y_still_draw() -> None:
    shown = graph("y = x^2", "x^2 + y^2 = 4", "(1, 2)", "y < x")
    plain = replace(shown, complex=False)
    assert [one.kind for one in read_graph(shown).lines] == [
        one.kind for one in read_graph(plain).lines
    ]
    assert paths(shown) == paths(plain)


# Regions


REGIONS: list[tuple[str, Test]] = [
    ("|z| < 2", lambda z: abs(z) < 2),
    ("|z - 1 - i| >= 2", lambda z: abs(z - 1 - 1j) >= 2),
    ("1 < |z| <= 3", lambda z: 1 < abs(z) <= 3),
    ("|z - 1| < |z + i|", lambda z: abs(z - 1) < abs(z + 1j)),
    ("|z| > 2|z - 3|", lambda z: abs(z) > 2 * abs(z - 3)),
    ("Re(z) > 1", lambda z: z.real > 1),
    ("Im(z) <= -1", lambda z: z.imag <= -1),
    ("0 < arg(z) < pi/4", lambda z: 0 < cmath.phase(z) < math.pi / 4),
    ("arg(z) > pi/4", lambda z: cmath.phase(z) > math.pi / 4),
    ("arg(z) < pi/4", lambda z: cmath.phase(z) < math.pi / 4),
    ("arg(z - 1) <= -pi/2", lambda z: cmath.phase(z - 1) <= -math.pi / 2),
    ("-3pi/4 < arg(z + 1) < 3pi/4", lambda z: abs(cmath.phase(z + 1)) < 3 * math.pi / 4),
    ("|z^2 - 1| < 3", lambda z: abs(z * z - 1) < 3),
    ("|z| < 3 {Im(z) > 0}", lambda z: abs(z) < 3 and z.imag > 0),
]


def holds(outlines: Sequence[Path], place: complex) -> bool:
    """Whether a place is in what is filled, by the even-odd rule."""
    inside, x, y = False, place.real, place.imag
    for outline in outlines:
        for (x0, y0), (x1, y1) in pairwise([*outline, outline[0]]):
            if (y0 > y) != (y1 > y) and x < x0 + (y - y0) / (y1 - y0) * (x1 - x0):
                inside = not inside
    return inside


@pytest.mark.parametrize(("text", "test"), REGIONS, ids=[one[0] for one in REGIONS])
def test_a_region(text: str, test: Test) -> None:
    shown = graph(text)
    said = read_graph(shown)
    assert not said.errors()
    (found,) = region.filled(shown, said, VIEW, WIDTH, HEIGHT)
    seen = {True: 0, False: 0}
    for i in range(41):
        for j in range(29):
            place = complex(-7.93 + i * 0.397, -5.93 + j * 0.411)
            near = {test(place + 0.03 * complex(a, b)) for a in (-1, 0, 1) for b in (-1, 0, 1)}
            if len(near) == 1:
                assert holds(found.outlines, place) == test(place), place
                seen[test(place)] += 1
    assert min(seen.values()) > 10


def test_the_edges_of_regions() -> None:
    shown = graph("1 < |z| <= 3")
    edges = region.drawn(shown, read_graph(shown), VIEW, WIDTH, HEIGHT)
    sizes = {
        one.style: {round(math.hypot(*p), 1) for path in one.paths for p in path} for one in edges
    }
    assert sizes == {LineStyle.DASHED: {1.0}, LineStyle.SOLID: {3.0}}


def test_the_overlap_of_regions() -> None:
    shown = graph("|z| < 3", "0 < arg(z) < pi/2")
    found = region.filled(shown, read_graph(shown), VIEW, WIDTH, HEIGHT)
    assert [one.index for one in found] == [0, 1, None]
    for place, there in ((1 + 1j, True), (-1 + 1j, False), (3 + 3j, False)):
        assert holds(found[-1].outlines, place) == there
    apart = graph("|z| < 1", "|z| > 2")
    assert region.meeting(apart, read_graph(apart), VIEW, WIDTH, HEIGHT)


# Roots


@pytest.mark.parametrize(
    ("text", "power", "of", "centre"),
    [
        ("z^3 = 8", 3, 8, 0),
        ("z^2 = -4", 2, -4, 0),
        ("z^4 = 1 + i", 4, 1 + 1j, 0),
        ("z^5 = 32i", 5, 32j, 0),
        ("(z - 1)^3 = 8", 3, 8, 1),
        ("z^30 = 1", 30, 1, 0),
    ],
)
def test_roots(text: str, power: int, of: complex, centre: complex) -> None:
    shown = graph(text)
    said = read_graph(shown).lines[0]
    found = [complex(*p) for p in _roots(said)]
    assert said.kind is LineKind.ROOTS and len(found) == power
    for root in found:
        assert (root - centre) ** power == pytest.approx(of, abs=1e-9 * max(abs(of), 1) * 50)
    assert min(abs(a - b) for a in found for b in found if a is not b) > 0.1
    circle = said.argand.circle if said.argand is not None else None
    assert circle is not None and circle.centre == centre
    assert circle.radius == pytest.approx(abs(of) ** (1 / power))


def _roots(said: Read) -> list[tuple[float, float]]:
    return list(places_of(said, {}))


# Wrong lines


@pytest.mark.parametrize(
    ("lines", "says"),
    [
        (["|z - 2| = -3"], "never below 0"),
        (["|z| < -1"], "never below 0"),
        (["arg(z) = 5"], "above \u2212π and at most π"),
        (["z^31 = 1"], "up to n = 30"),
        (["z^3 + z = 1"], "Only roots such as"),
        (["z + 1"], "Give “z” a value first"),
        (["z = 1 + i", "|z - 1| = 2"], "z has a value in another line"),
        (["z > 2"], "no order"),
        (["i = 2"], "i is the imaginary unit here"),
        (["z = 1 + i", "y = z x"], "has to be a real number"),
        (["1/0"], "no value"),
        (["arg((z - 2)/(z + 2)) < pi/3"], "with = only"),
    ],
)
def test_a_wrong_line_says_why_and_draws_nothing(lines: list[str], says: str) -> None:
    shown = graph(*lines)
    found = read_graph(shown)
    assert says in found.lines[-1].error
    last = len(lines) - 1
    assert not [one for one in plane.arrows(shown, found) if one.index == last]
    assert not [one for one in plane.marks(shown, found) if one.index == last]
    assert not [one for one in region.drawn(shown, found, VIEW, WIDTH, HEIGHT) if one.index == last]
    assert not region.filled(shown, found, VIEW, WIDTH, HEIGHT)


# The switch


def test_with_the_switch_off_i_and_z_are_letters() -> None:
    plain = Graph(tuple(map(GraphLine, ("i = 2", "y = i x", "z = 3", "y = z x^i", "z(x) = 2x"))))
    found = read_graph(plain)
    assert [one.kind for one in found.lines] == [
        LineKind.SLIDER, LineKind.CURVE, LineKind.SLIDER, LineKind.CURVE, LineKind.CURVE,
    ]  # fmt: skip
    assert not any(one.argand for one in found.lines)
    for text in ("|z| = 2", "z = 3 + 4i", "arg(z) = 1", "conj(z)"):
        said = read_graph(Graph((GraphLine(text),))).lines[0]
        assert said.kind is LineKind.ERROR and said.argand is None
    stored = json.loads(plain.to_json())
    assert "complex" not in stored and not any("polar" in line for line in stored["lines"])
    assert plain.as_drawn() is plain or plain.as_drawn() == plain


def test_switching_there_and_back_changes_nothing() -> None:
    plain = Graph(tuple(map(GraphLine, ("i = 2", "y = i x"))), view=View(0, 100, 0, 1), x_label="t")
    on = plain.in_complex(True)
    assert on.lines == plain.lines and (on.x_label, on.y_label) == ("t", "Im")
    assert on.in_complex(False) == plain


def test_a_unit_is_as_long_up_as_across() -> None:
    shown = replace(graph("|z| = 2"), view=View(0, 100, 0, 1), x_angle=True)
    drawn = shown.as_drawn()
    assert drawn.view.equal and not drawn.x_angle
    assert drawn.view.x_min <= 0 and drawn.view.x_max >= 100
    assert shown.view == View(0, 100, 0, 1)  # kept for when the switch is off again


# The unit of the angles


def test_the_other_unit_keeps_every_number() -> None:
    lines = (
        "w = 2(cos(pi/3) + i sin(pi/3))", "3e^(i pi/6)", "arg(z - 1) = pi/4", "0 < arg(z) < pi/2",
        "arg((z - 2)/(z + 2)) = pi/3", "c = |w|", "d = 2c", "|z| = d",
    )  # fmt: skip
    shown = graph(*lines)
    turned = in_unit(shown, True)
    assert [line.text for line in turned.lines][2:] == [
        "arg(z - 1) = 45", "0 < arg(z) < 90", "arg((z - 2)/(z + 2)) = 60",
        "c = |w|", "d = 2c", "|z| = d",
    ]  # fmt: skip
    assert turned.view == shown.view
    there, here = read_graph(turned).lines, read_graph(shown).lines
    for one, other in zip(there, here, strict=True):
        if one.argand is not None and one.argand.value is not None:
            assert other.argand is not None
            assert one.argand.value == pytest.approx(other.argand.value, abs=1e-9)
    back = in_unit(turned, False)
    assert [line.text for line in back.lines][2:] == list(lines)[2:]


# Kept


def full(degrees: bool = False) -> Graph:
    lines = (
        GraphLine("w = 3 + 4i", "red", LineStyle.DASHED, polar=True),
        GraphLine("conj(w)", "green"),
        GraphLine("a = 2", low=0, high=9),
        GraphLine("|z - a| = 3", "yellow"),
        GraphLine("|z| = |z - 2i|"),
        GraphLine("arg(z - 1) = pi/4"),
        GraphLine("arg((z - 2)/(z + 2)) = pi/3"),
        GraphLine("0 < arg(z) < pi/4", "red"),
        GraphLine("z^3 = 8", "white"),
        GraphLine("|z| + |z - 2| = 5"),
        GraphLine("i = 2"),
        GraphLine("0"),
        GraphLine("y = x^2"),
        GraphLine("e^(i pi/3)", hidden=True),
    )
    return in_unit(Graph(lines).in_complex(True), degrees)


@pytest.mark.parametrize("degrees", [False, True])
def test_stored_and_read_again(degrees: bool) -> None:
    shown = full(degrees)
    assert Graph.from_json(shown.to_json()) == shown
    stored = json.loads(shown.to_json())
    assert stored["complex"] is True and stored["lines"][0]["polar"] is True


@pytest.mark.parametrize("degrees", [False, True])
def test_lines_latex_lines(degrees: bool) -> None:
    shown = full(degrees)
    code = to_tikz(shown)
    assert code.isascii() and "axis equal image" in code
    done = from_tikz(code, shown)
    assert not done.problems and done.graph == shown
    fresh = from_tikz(code)
    assert not fresh.problems and fresh.graph is not None and fresh.graph.complex
    assert sorted(line.text.replace(" ", "") for line in fresh.graph.lines) == sorted(
        line.text.replace(" ", "") for line in shown.lines
    )
    assert [line.polar for line in fresh.graph.lines].count(True) == 1


def test_a_long_label_in_latex_stays_in_the_picture() -> None:
    shown = Graph(tuple(GraphLine(t, polar=True) for t in ("3 + 4i", "-3 - 4i")), complex=True)
    code = to_tikz(shown)
    assert "node[above left, black]" in code and "node[below right, black]" in code
    assert "node[above right, black] {$w$}" in to_tikz(graph("w = 3 + 4i"))


def test_the_latex_of_an_old_graph_says_nothing_of_it() -> None:
    assert "complex" not in to_tikz(Graph((GraphLine("y = x^2"),)))


def test_in_words() -> None:
    said = description(full())
    assert said.startswith("Complex plane with ")
    for part in ("conj(w) = 3 - 4i", "modulus 5", "the roots of z^3 = 8"):
        assert part in said
    assert description(Graph((GraphLine(""),), complex=True)) == "Empty complex plane"
