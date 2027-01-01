r"""Geometry diagrams as TikZ (task 9.25): what the app writes comes back the same, code as others
write it is read, and what is not supported names its line."""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

from notes_helper.core import geometry as geo
from notes_helper.core.geometry import (
    Angle,
    Arc,
    Arrow,
    Circle,
    Diagram,
    Edge,
    Fill,
    Line,
    Mark,
    Point,
    Polygon,
    Shape,
    Side8,
    Sign,
    angle,
)
from notes_helper.core.geometry_tikz import MAX_LENGTH, Code, from_tikz, to_tikz
from notes_helper.core.graph import LineStyle

TRIANGLE = Diagram(
    (Point("A", 0, 3, "A"), Point("B", 0, 0, "B"), Point("C", 4, 0, "C")),
    (
        Polygon(("A", "B", "C"), (Edge("3 cm"), Edge("4 cm"), Edge("5 cm", True, Mark.TWO))),
        angle("A", "B", "C", sign=Sign.RIGHT),
        angle("A", "C", "B", label="θ", sign=Sign.THREE),
    ),
)


def picture(*lines: str) -> str:
    return "\n".join([r"\begin{tikzpicture}", *lines, r"\end{tikzpicture}"])


def read(*lines: str) -> Diagram:
    code = from_tikz(picture(*lines))
    assert code.problems == ()
    return code.diagram


POINTS = (r"\coordinate (A) at (0,3);", r"\coordinate (B) at (0,0);", r"\coordinate (C) at (4,0);")


# There and back


def test_what_it_writes_is_as_agreed() -> None:
    lines = to_tikz(TRIANGLE).split("\n")
    assert lines[:3] == [
        r"% needs \usepackage{tikz}",
        r"% needs \usetikzlibrary{angles, quotes}",
        r"\begin{tikzpicture}",
    ]
    assert lines[3:6] == list(POINTS)
    assert r"\pic[draw=yellow, angle radius=3mm] {right angle=C--B--A};" in lines
    assert r"\fill (B) circle[radius=2pt] node[below left] {$B$};" in lines
    assert "angles" not in to_tikz(replace(TRIANGLE, shapes=()))  # only what it needs


def _random(seed: int) -> Diagram:
    rng = random.Random(seed)
    labels = (
        "",
        "x",
        "5 cm",
        "θ",
        "30°",
        "A'",
        r"$\sqrt{2}$",
        'a "b", {c]',
        r"$\sqrt{2}$ m & 5% _",
        "$x$ # $y$",
        "$5",
        "$%$",
        "50% & up_to #1",
        "∠ABC = 2x",
        "~^",
    )
    names = "ABCDEFGH"
    spots = rng.sample([(x / 2, y / 2) for x in range(-8, 9) for y in range(-8, 9)], len(names))
    points = tuple(
        Point(
            name,
            *spot,
            rng.choice(("", name, "Q'", "given")),
            rng.random() < 0.7,
            rng.choice(tuple(Side8)),
            rng.choice(geo.COLOURS),
        )
        for name, spot in zip(names, spots, strict=True)
    )
    shapes: list[Shape] = []
    for _ in range(10):
        count = rng.randint(3, 6)
        some = tuple(rng.sample(names, count))
        colour, style = rng.choice(geo.COLOURS), rng.choice(tuple(LineStyle))

        def edge() -> Edge:
            label = rng.choice(labels)
            return Edge(label, bool(label) and rng.random() < 0.5, rng.choice(tuple(Mark)))

        shapes.append(
            rng.choice(
                (
                    Line(some[0], some[1], edge(), rng.choice(tuple(Arrow)), style, colour),
                    Polygon(some, tuple(edge() for _ in some), Fill.SHADE, style, colour),
                    Circle(some[0], rng.randint(1, 60) / 10, Fill.NONE, style, colour),
                    Circle(some[1], rng.randint(1, 60) / 10, Fill.ONLY, colour=colour),
                    Arc(some[0], rng.randint(1, 60) / 10, rng.randint(0, 359), 0, style, colour),
                    angle(
                        *some[:3],
                        label=rng.choice(labels),
                        sign=rng.choice(tuple(Sign)),
                        large=rng.random() < 0.3,
                        colour=colour,
                    ),
                )
            )
        )
    shapes = [replace(s, end=s.start + 77) if isinstance(s, Arc) else s for s in shapes]
    seen: set[tuple[object, ...]] = set()
    kept: list[Shape] = []
    for shape in shapes:  # read as one: two angles in a corner, a circle and its own fill
        if isinstance(shape, Angle | Circle):
            key = (*shape.joined, getattr(shape, "radius", None))
            if key in seen:
                continue
            seen.add(key)
        kept.append(shape)
    return Diagram(points, tuple(kept))


def _as_drawn(diagram: Diagram) -> Diagram:
    """Without what does not show: a name that is where it would go by itself has no place of
    its own, and neither has a point with no name or the colour of nothing."""
    sides = geo.auto_sides(diagram)
    points = []
    for p in diagram.points:
        auto = p.side is sides[p.name] or not p.label
        colour = p.colour if p.dot or p.label else "white"
        points.append(replace(p, side=Side8.AUTO if auto else p.side, colour=colour))
    shapes = [
        replace(s, fill=True) if isinstance(s, Angle) and s.sign is Sign.RIGHT else s
        for s in diagram.shapes
    ]
    places = diagram.places()  # between two sides that lie on each other nothing is drawn
    shapes = [
        replace(s, large=False) if isinstance(s, Angle) and not geo.turn(s, places)[1] else s
        for s in shapes
    ]
    return Diagram(tuple(points), tuple(shapes))


@pytest.mark.parametrize("seed", range(300))
def test_any_diagram_comes_back_the_same(seed: int) -> None:
    diagram = _random(seed)
    code = from_tikz(to_tikz(diagram))
    assert code.problems == () and code.remarks == ()
    assert code.diagram == _as_drawn(diagram)
    assert to_tikz(code.diagram) == to_tikz(diagram)


def test_a_full_diagram_is_not_too_long() -> None:
    points = tuple(Point(f"P{i}", i, -i, f"P{i}") for i in range(geo.MAX_POINTS))
    lines = tuple(
        Line(f"P{i % 60}", f"P{(i + 7) % 60}", Edge("12.5 cm", mark=Mark.ONE), colour="green")
        for i in range(geo.MAX_SHAPES)
    )
    text = to_tikz(Diagram(points, lines))
    assert len(text) < MAX_LENGTH and from_tikz(text).problems == ()


# As others write it


def test_places_can_be_numbers() -> None:
    made = read(r"\draw (0,0) -- (3,0) -- (90:2);")
    assert [p.at for p in made.points] == [(0, 0), (3, 0), (0, 2)]
    assert not any(p.dot for p in made.points) and len(made.shapes) == 2
    closed = read(r"\draw[thick] (0,0) -- (3,0) -- (3,2) -- cycle;")
    assert isinstance(closed.shapes[0], Polygon) and closed.shapes[0].fill is Fill.NONE


def test_a_rectangle_becomes_a_polygon() -> None:
    made = read(r"\filldraw[blue, fill opacity=.2] (0,0) rectangle (3,2);")
    (shape,) = made.shapes
    assert isinstance(shape, Polygon) and shape.fill is Fill.SHADE
    assert [made.at(n) for n in shape.points] == [(0, 0), (3, 0), (3, 2), (0, 2)]
    after = read(r"\draw (0,0) rectangle ++(1,1);")
    assert after.points[2].at == (1, 1)


def test_circles_and_arcs_in_each_way_of_writing_them() -> None:
    for text in ("circle (2)", "circle[radius=2]", "circle (2cm)", "circle [radius=20mm]"):
        assert read(POINTS[1], rf"\draw (B) {text};").shapes == (Circle("B", 2),)
    for text in (
        r"\draw (B) ++(30:2) arc (30:120:2);",
        r"\draw (B) ++(30:2) arc[start angle=30, end angle=120, radius=2];",
        r"\draw (B) ++(30:2) arc[start angle=30, delta angle=90, radius=2cm];",
        r"\draw (B) ++(120:2) arc (120:30:2);",
    ):
        assert read(POINTS[1], text).shapes == (Arc("B", 2, 30, 120),)
    own = read(r"\draw (2,0) arc (0:90:2);")  # its centre has no point yet
    assert own.points[0].at == (0, 0) and not own.points[0].dot


def test_a_fill_and_its_edge_are_one_shape() -> None:
    fill, draw = (
        r"\fill[blue, fill opacity=0.2] (A) -- (B) -- (C) -- cycle;",
        r"\draw[blue] (A) -- node[left, black] {3 cm} (B) -- (C) -- cycle;",
    )
    for lines in ((fill, draw), (draw, fill)):
        (shape,) = read(*POINTS, *lines).shapes
        assert isinstance(shape, Polygon) and shape.fill is Fill.SHADE
        assert shape.edges[0] == Edge("3 cm")
    assert len(read(*POINTS, fill, draw.replace("blue", "red")).shapes) == 2


def test_labels_on_a_side_and_on_a_point_in_one_path() -> None:
    made = read(
        r"\coordinate (A) at (0,0); \coordinate (B) at (4,0);",
        r"\draw[->] (A) node[left] {$A$} -- (B) node[midway, below] {$c$} node[right] {$B$};",
    )
    assert made.shapes == (Line("A", "B", Edge("c", flip=True), Arrow.END),)
    assert [(p.label, p.side) for p in made.points] == [("A", Side8.AUTO), ("B", Side8.AUTO)]
    auto = read(*POINTS, r"\draw (B) -- node[auto] {x} (C) (C) -- node[auto, swap] {y} (A);")
    assert [s.edge.flip for s in auto.shapes if isinstance(s, Line)] == [False, False]


def test_an_arrow_is_only_at_the_ends_of_a_path() -> None:
    made = read(*POINTS, r"\draw[<->, red] (A) -- (B) -- (C);")
    assert [s.arrow for s in made.shapes if isinstance(s, Line)] == [Arrow.START, Arrow.END]


def test_angles_in_each_way_of_writing_them() -> None:
    for text in (
        r'\pic[draw, "$\theta$"] {angle=A--C--B};',
        r"\pic [draw, pic text={$\theta$}, angle radius=1cm] {angle = A--C--B};",
        r'\draw (A) -- (C) pic[draw, "$\theta$"] {angle=A--C--B};',
    ):
        found = [s for s in read(*POINTS, text).shapes if isinstance(s, Angle)]
        assert found == [angle("A", "C", "B", label="θ", fill=False, colour="white")]
    outer = read(*POINTS, r"\pic[draw] {angle=B--C--A};").shapes[0]
    assert isinstance(outer, Angle) and outer.large


def test_a_whole_document_can_be_pasted() -> None:
    code = from_tikz(
        "\\documentclass[tikz]{standalone}\n\\usepackage{tikz}\n\\usetikzlibrary{angles}\n"
        "\\begin{document}\n" + picture(*POINTS) + "\n\\end{document}\n"
    )
    assert code == Code(Diagram(tuple(Point(n, *p, dot=False) for n, p in _PLACES)))


_PLACES = (("A", (0, 3)), ("B", (0, 0)), ("C", (4, 0)))


def test_what_only_latex_uses_is_said() -> None:
    code = from_tikz(picture(r"\draw[very thick, blue!60, rounded corners=2pt] (0,0) -- (1,1);"))
    assert code.problems == ()
    assert code.remarks == ("very thick", "blue!60", "rounded corners=2pt")
    full = from_tikz(picture(r"\fill[blue] (0,0) -- (1,1) -- (1,0) -- cycle;"))
    assert full.remarks == ("fill opacity=1",)


# What is not supported


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (r"\draw (A) .. controls (1,1) .. (C);", "has a curve (..), which is not supported"),
        (r"\draw (A) -| (C);", "is not supported: -|"),
        (r"\draw (A) -- (D);", "uses the point (D), which is not there yet"),
        (r"\draw (A) -- (C)", "a ; is missing"),
        (r"\draw (A) --;", "-- needs a place after it"),
        (r"\draw[orange] (A) -- (C);", "orange. Use blue, green"),
        (r"\draw[snake] (A) -- (C);", "is not supported: snake"),
        (r"\draw ($(A)!0.3!(B)$) -- (C);", "a place that is worked out"),
        (r"\draw (A) -- (sqrt(2),1);", "sqrt(2"),
        (r"\draw (A) -- +(1,1);", "a single +"),
        (r"\draw (A) -- (A);", "from a point to itself"),
        (r"\draw (A) circle (0);", "too small"),
        (r"\draw (A) circle (2pt);", "a dot that is not filled"),
        (r"\draw (A) ellipse (2 and 1);", "is not supported: ellipse"),
        (r"\draw (A) arc (0:0:1);", "has no length"),
        (r"\draw (A) rectangle (B);", "is flat"),
        (r"\filldraw (A) -- (B) -- (C);", "close the shape with -- cycle"),
        (r"\coordinate (A) at (1,1);", "there is a point (A) already"),
        (r"\coordinate (A.b) at (1,1);", "is not a name for a point"),
        (r"\coordinate (D) at (1,1e9);", "Write a number"),
        (r"\coordinate (D) at (1,99999);", "too far away"),
        (r"\foreach \x in {1,2} \draw (\x,0) -- (\x,1);", r"\foreach"),
        (r"\pic[draw] {angle=A--B--D};", "uses the point (D)"),
        (r"\pic[draw] {cube};", "only {angle=A--B--C}"),
        (r"\pic[draw] {angle=A--B--A};", "needs three points"),
        (r"\node {hello};", r"write \node at"),
        (r"\begin{axis}", r"\begin{axis}"),
        (r"\draw[blue (A) -- (B);", "never closed"),
        ("words", "is not supported: words"),
    ],
)
def test_what_is_not_supported_names_its_line(line: str, message: str) -> None:
    code = from_tikz(picture(*POINTS, line, r"\draw (B) -- (C);"))
    assert code.problems, line
    problem = code.problems[0]
    assert problem.line == 5 and message in problem.message, problem
    if "never closed" not in message:
        assert Line("B", "C") in code.diagram.shapes  # the rest is still drawn
        assert len(code.problems) == 1


def test_nothing_of_a_line_that_is_wrong_is_half_read() -> None:
    code = from_tikz(picture(*POINTS, r"\draw (7,7) -- (8,8) -- (D);"))
    assert len(code.diagram.points) == 3 and code.diagram.shapes == ()


@pytest.mark.parametrize("text", ["", "  \n", r"\draw (0,0) -- (1,1);", r"\begin{tikzpicture}"])
def test_what_is_not_a_picture_says_so(text: str) -> None:
    assert any("tikzpicture" in p.message for p in from_tikz(text).problems)


def test_code_that_is_too_long_is_not_read() -> None:
    code = from_tikz(picture(*["%" * 100] * 300))
    assert "longer than 20,000" in code.problems[0].message


def test_any_broken_code_is_read_without_a_crash() -> None:
    rng = random.Random(5)
    for seed in range(40):
        text = to_tikz(_random(seed))
        for _ in range(30):
            start = rng.randrange(len(text))
            cut = (
                text[:start]
                + rng.choice(("", "(", "}", "[", ";", "--", "\\", "$"))
                + (text[start + rng.randrange(6) :])
            )
            made = from_tikz(cut).diagram
            assert Diagram.from_json(made.to_json()) == made
