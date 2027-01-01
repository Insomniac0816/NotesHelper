"""Constructions and measures of a geometry diagram (task 10.5): each is right, and still is after
any of its points was moved; what has no place hides and comes back; and all of it survives JSON
and LaTeX."""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable
from dataclasses import replace

import pytest

from notes_helper.core import geometry as geo
from notes_helper.core.geometry import (
    Angle,
    Circle,
    Diagram,
    Edge,
    Line,
    Place,
    Point,
    Polygon,
    Ref,
    Sign,
    Spot,
    Tool,
    angle,
)
from notes_helper.core.geometry_construct import (
    NO_CIRCLE,
    NO_LINE,
    ON_LINE,
    SAME_LINE,
    Builder,
)
from notes_helper.core.geometry_rules import COUNTS, Made, Rule
from notes_helper.core.geometry_tikz import MAX_LENGTH, from_tikz, to_tikz


def points(**places: Place) -> tuple[Point, ...]:
    return tuple(Point(n, *at, n) for n, at in places.items())


FIELD = Diagram(
    points(A=(0, 0), B=(4, 1), C=(1, 3), D=(3, -2), O=(-3, 1), P=(1, -3)),
    (Line("A", "B"), Line("C", "D"), Circle("O", 1.5), Polygon(("A", "B", "C"))),
)


def made(kind: Made, *clicks: str | int, on: Diagram = FIELD) -> geo.Placed:
    """``kind`` made with a click on each point or shape of ``clicks``."""
    pen = Builder()
    pen.build(kind)
    placed = geo.Placed(on)
    for one in clicks:
        if isinstance(one, int):
            at = on.at(on.shapes[one].joined[0])
            spot = Spot(*at, on=Ref(one))
        else:
            spot = Spot(*on.at(one), one)
        placed = pen.place(on, spot)
    return placed


def level(a: Place, b: Place, c: Place, d: Place) -> float:
    """How far AB and CD are from parallel: the sine of the angle between them."""
    x, y, u, v = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    return (x * v - y * u) / (math.hypot(x, y) * math.hypot(u, v))


def upright(a: Place, b: Place, c: Place, d: Place) -> float:
    x, y, u, v = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    return (x * u + y * v) / (math.hypot(x, y) * math.hypot(u, v))


Check = Callable[[Diagram], None]
close = pytest.approx


def _midpoint(d: Diagram) -> None:
    m, a, b = (d.at(n) for n in "MAB")
    assert m == close(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))


def _foot(d: Diagram) -> None:
    e, p, a, b = (d.at(n) for n in "EPAB")
    assert upright(p, e, a, b) == close(0, abs=1e-9)
    assert level(a, e, a, b) == close(0, abs=1e-9)


def _parallel(d: Diagram) -> None:
    (one, two), p, a, b = d.shapes[-1].joined, d.at("P"), d.at("A"), d.at("B")
    assert level(d.at(one), d.at(two), a, b) == close(0, abs=1e-9)
    assert math.dist(d.at(one), d.at(two)) == close(math.dist(a, b))
    assert math.dist(p, d.at(one)) == close(math.dist(p, d.at(two)))
    assert level(p, d.at(one), a, b) == close(0, abs=1e-9)


def _bisector(d: Diagram) -> None:
    line = next(s for s in d.shapes if isinstance(s, Line) and s.a.startswith("E"))
    for end in line.joined:
        assert math.dist(d.at(end), d.at("A")) == close(math.dist(d.at(end), d.at("B")))
    _midpoint(d)


def _angle(d: Diagram) -> None:
    a, b, c, e = (d.at(n) for n in "ABCE")

    def size(one: Place, two: Place) -> float:
        return abs((geo.way(b, one) - geo.way(b, two) + 180) % 360 - 180)

    assert size(a, e) == close(size(e, c))
    assert level(a, e, a, c) == close(0, abs=1e-9)


def _tangent(d: Diagram) -> None:
    circle = next(s for s in d.shapes if isinstance(s, Circle))
    for name in "EF":
        touch = d.at(name)
        assert math.dist(touch, d.at("O")) == close(circle.radius)
        assert upright(d.at("O"), touch, touch, d.at("P")) == close(0, abs=1e-9)
    assert math.dist(d.at("E"), d.at("F")) > 0.1


def _meet(d: Diagram) -> None:
    a, b, c, e, at = (d.at(n) for n in "ABCDE")
    assert level(a, at, a, b) == close(0, abs=1e-9)
    assert level(c, at, c, e) == close(0, abs=1e-9)


CASES: list[tuple[Made, tuple[str | int, ...], str, Check]] = [
    (Made.MIDPOINT, (0,), "AB", _midpoint),
    (Made.FOOT, ("P", 0), "PAB", _foot),
    (Made.PARALLEL, ("P", "A", "B"), "PAB", _parallel),
    (Made.BISECTOR, ("A", "B"), "AB", _bisector),
    (Made.ANGLE, ("A", "B", "C"), "ABC", _angle),
    (Made.TANGENT, ("P", 2), "PO", _tangent),
    (Made.MEET, (0, "C", "D"), "ABCD", _meet),
]
KINDS = [c[0].value for c in CASES]


def whole() -> Diagram:
    """Every construction in one diagram."""
    diagram = FIELD
    for kind, clicks, _, _ in CASES:
        diagram = made(kind, *clicks, on=diagram).diagram
    return diagram


# Each construction


@pytest.mark.parametrize(("kind", "clicks", "of", "check"), CASES, ids=KINDS)
def test_each_is_right_and_stays_so_when_a_point_moves(
    kind: Made, clicks: tuple[str | int, ...], of: str, check: Check
) -> None:
    placed = made(kind, *clicks)
    assert placed.message == "" and placed.ref is not None
    check(placed.diagram)
    rng = random.Random(5)
    for name in of:
        for _ in range(20):
            by = rng.uniform(-1, 1), rng.uniform(-1, 1)
            moved = geo.move(placed.diagram, [name], by)
            assert moved.at(name) != placed.diagram.at(name)
            check(moved)
    # Several at once, and by typing where it is used: nothing goes round the rules.
    check(geo.move(placed.diagram, [p.name for p in placed.diagram.points], (0.5, -1)))


def test_a_tangent_follows_the_size_of_its_circle() -> None:
    diagram = made(Made.TANGENT, "P", 2).diagram
    _tangent(geo.with_value(diagram, Ref(2), "radius", 3.0))
    # Two round one centre: each keeps its own, even at the same size on the way.
    two = replace(FIELD, shapes=(*FIELD.shapes, Circle("O", 1.0)))
    both = made(Made.TANGENT, "P", 2, on=two).diagram
    for radius in (1.0, 2.5):
        both = geo.with_value(both, Ref(2), "radius", radius)
    _tangent(both)
    assert geo.with_value(both, Ref(4), "radius", 0.5).places() == both.places()


def test_what_each_one_makes() -> None:
    foot = made(Made.FOOT, "P", 0)
    assert foot.ref == Ref(4)  # its line, so that its label and colour are at hand
    assert foot.diagram.shapes[4:] == (
        Line("P", "E"),
        angle("B", "E", "P", sign=Sign.RIGHT),  # to the end that is further away
    )
    bisector = made(Made.BISECTOR, 0).diagram
    assert [p.name for p in bisector.points[6:]] == ["M", "E1", "E2"]
    ends = bisector.points[-2:]
    assert not any(p.dot or p.label for p in ends)
    assert len(made(Made.TANGENT, "P", 2).diagram.shapes) == 6
    middle = made(Made.MIDPOINT, Ref(3, side=1).index)  # a polygon's first side is AB
    assert middle.ref == Ref(6, point=True)
    assert middle.diagram.points[-1].made == Rule(Made.MIDPOINT, ("A", "B"))


def test_the_same_one_again_is_only_selected() -> None:
    for kind, clicks, _, _ in CASES:
        once = made(kind, *clicks)
        again = made(kind, *clicks, on=once.diagram)
        assert again.diagram is once.diagram or again.diagram == once.diagram
        assert again.ref == once.ref
    middle = made(Made.MIDPOINT, "B", "A", on=made(Made.BISECTOR, 0).diagram)
    assert len(middle.diagram.points) == 9  # the midpoint was there


def test_a_line_can_start_at_a_new_point() -> None:
    pen = Builder()
    pen.build(Made.FOOT)
    assert pen.place(FIELD, Spot(2, 3)).diagram == FIELD  # nothing until it is all there
    assert pen.preview(FIELD, None).at("E") == (2, 3)
    done = pen.place(FIELD, Spot(0, 0, on=Ref(0)))
    assert done.diagram.points[6].at == (2, 3) and done.diagram.points[6].made is None
    assert done.diagram.points[7].made == Rule(Made.FOOT, ("E", "A", "B"))
    assert not pen.spots


@pytest.mark.parametrize(
    ("kind", "clicks", "message"),
    [
        (Made.FOOT, ("A", 0), ON_LINE),
        (Made.PARALLEL, ("A", 0), ON_LINE),
        (Made.MEET, (0, "B", "A"), SAME_LINE),
        (Made.TANGENT, ("O", 2), "Tangents start outside the circle"),
        (Made.TANGENT, ("P", 0), "Tangents"),
    ],
)
def test_what_cannot_be_made_says_why(
    kind: Made, clicks: tuple[str | int, ...], message: str
) -> None:
    if clicks == ("P", 0):
        pen = Builder()
        pen.build(kind)
        pen.place(FIELD, Spot(1, -3, "P"))
        placed = pen.place(FIELD, Spot(3, 3))
        assert placed.message == NO_CIRCLE and pen.spots  # the point is still chosen
        return
    placed = made(kind, *clicks)
    assert placed.diagram == FIELD and placed.message.startswith(message)


def test_an_empty_place_is_no_line() -> None:
    pen = Builder()
    pen.build(Made.MIDPOINT)
    assert pen.place(FIELD, Spot(9, 9)).message == NO_LINE


def test_the_limits_hold_for_what_is_made() -> None:
    many = tuple(Point(f"Q{i}", i, 9) for i in range(geo.MAX_POINTS - 7))
    full = replace(FIELD, points=(*FIELD.points, *many))
    assert len(made(Made.MIDPOINT, 0, on=full).diagram.points) == geo.MAX_POINTS
    refused = made(Made.PARALLEL, "P", 0, on=full)
    assert refused.diagram == full and "60 points" in refused.message


# No place


def _hidden(diagram: Diagram) -> list[str]:
    return [
        geo.ref_name(diagram, ref) for ref in geo.listed(diagram) if geo.is_hidden(diagram, ref)
    ]


def test_a_point_inside_the_circle_has_no_tangent_until_it_is_out_again() -> None:
    there = made(Made.TANGENT, "P", 2).diagram
    gone = geo.move(there, ["P"], (-4, 3.8))
    assert _hidden(gone) == ["Point E", "Line PE", "Point F", "Line PF"]
    assert geo.reason(gone, "E") == "P is inside the circle, so it has no tangent"
    assert [geo.ref_note(gone, r) for r in geo.listed(gone)][-4:] == ["no place", "hidden"] * 2
    assert "PE" not in geo.description(gone) and geo.bounds(gone) == geo.bounds(
        geo.without_all(gone, [Ref(6, point=True), Ref(7, point=True)])
    )
    touch = there.at("E")
    assert geo.near_point(gone, touch, 0.01) is None and geo.hit(gone, touch, 0.01) == Ref(2)
    back = geo.move(gone, ["P"], (4, -3.8))
    assert back == there and not _hidden(back)


def test_parallel_lines_do_not_meet() -> None:
    there = made(Made.MEET, 0, 1).diagram
    middle = made(Made.MIDPOINT, "E", "P", on=there).diagram  # what hangs on it goes too
    gone = geo.move(middle, ["D"], (2, 6))
    assert geo.reason(gone, "E") == "AB and CD are parallel, so they do not meet"
    assert geo.reason(gone, "M") == "E has no place now"
    assert _hidden(gone) == ["Point E", "Point M"]
    nearly = geo.move(middle, ["D"], (2, 5.999))
    assert geo.reason(nearly, "E") == "AB and CD meet too far away"
    assert geo.move(gone, ["D"], (-2, -6)) == middle


def test_a_straight_angle_and_a_foot_on_an_end() -> None:
    there = made(Made.ANGLE, "A", "B", "C").diagram
    straight = geo.move(there, ["B"], (-3.5, 0.5))  # the middle of AC
    assert "in one line" in geo.reason(straight, "E")
    foot = made(Made.FOOT, "P", 0).diagram
    upright = geo.move(foot, ["P"], (-2, 7))  # its foot is at A now
    assert upright.at("E") == close((0, 0), abs=0.3)
    onto = Diagram(points(A=(0, 0), B=(4, 0), P=(2, 2)))
    square = made(Made.FOOT, "P", "A", "B", on=onto).diagram
    end = geo.move(square, ["P"], (2, 0))
    assert _hidden(end) == ["Angle BCP"]  # no corner there, though its line is
    assert geo.move(end, ["P"], (-2, 0)) == square


def test_nothing_is_made_where_there_is_no_place() -> None:
    inside = geo.move(FIELD, ["P"], (-4, 3.8))
    pen = Builder()
    pen.build(Made.TANGENT)
    pen.place(inside, Spot(*inside.at("P"), "P"))
    placed = pen.place(inside, Spot(0, 0, on=Ref(2)))
    assert placed.diagram == inside and "no tangent" in placed.message


# Deleting, joining, renaming, making free


def test_what_was_made_from_a_deleted_point_stays_as_a_free_one() -> None:
    there = made(Made.MIDPOINT, 0).diagram
    left = geo.without(there, Ref(0, point=True))
    middle = left.point("M")
    assert middle.made is None and middle.at == (2, 0.5)
    assert geo.move(left, ["B"], (1, 1)).at("M") == (2, 0.5)
    assert geo.move(left, ["M"], (1, 1)).at("M") == (3, 1.5)


def test_a_deleted_circle_leaves_its_tangents_and_the_others_theirs() -> None:
    two = replace(FIELD, shapes=(*FIELD.shapes, Circle("A", 1.0)))
    both = made(Made.TANGENT, "P", 4, on=made(Made.TANGENT, "P", 2, on=two).diagram).diagram
    left = geo.without(both, Ref(2))
    free = [p.name for p in left.points if p.made is None]
    assert free == [*"ABCDOPEF"]
    for name, place in both.places().items():
        assert left.at(name) == close(place, abs=1e-3)
    circle = next(i for i, s in enumerate(left.shapes) if isinstance(s, Circle))
    larger = geo.with_value(left, Ref(circle), "radius", 2.0)
    assert larger.at("G") != left.at("G") and larger.at("E") == left.at("E")


def test_make_free() -> None:
    there = made(Made.FOOT, "P", 0).diagram
    free = geo.with_value(there, Ref(6, point=True), "made", None)
    assert free.point("E").made is None
    assert free.at("E") == close(there.at("E"), abs=1e-3)
    assert free.shapes == there.shapes


def test_only_free_points_move() -> None:
    there = made(Made.FOOT, "P", 0).diagram
    assert geo.move(there, ["E"], (1, 1)) == there
    assert geo.free(there, geo.points_of(there, Ref(4))) == ("P",)
    assert geo.followers(there, ["A"]) == {"E"}
    assert geo.held_words(there, Ref(6, point=True)) == (
        "E is where the perpendicular from P meets AB. Move P, A or B, or make E free."
    )
    line = made(Made.PARALLEL, "P", 0)
    assert line.ref is not None
    assert geo.held_words(line.diagram, line.ref) == (
        "Line E1 E2 follows other points. Move P, A or B."
    )


def test_a_point_put_on_a_made_one_joins_it_unless_it_would_follow_itself() -> None:
    there = made(Made.MIDPOINT, 0).diagram
    onto = geo.move(there, ["P"], (1, 3.5))
    joined = geo.merged(onto, "P")
    assert joined.index_of("P") is None and joined.point("M").made is not None
    # C was there before M. Made from C, a point comes after M once C is M.
    far = made(Made.MIDPOINT, "C", "D", on=there).diagram
    by = 2 - 1, 0.5 - 3
    moved = geo.merged(geo.move(far, ["C"], by), "C")
    assert moved.index_of("C") is None
    assert moved.point("E").made == Rule(Made.MIDPOINT, ("M", "D"))
    assert moved.at("E") == close((2.5, -0.75))
    # A cannot join what comes from it, and a line cannot become a point.
    both = geo.move(there, ["A"], (4, 1))
    assert geo.merged(both, "A") == both


def test_a_new_name_goes_to_the_rules_too() -> None:
    there = made(Made.MIDPOINT, 0).diagram
    renamed = geo.renamed(there, 0, "X")
    assert renamed.point("M").made == Rule(Made.MIDPOINT, ("X", "B"))
    assert geo.ref_note(renamed, Ref(6, point=True)) == "midpoint of XB"


# Measures


def test_a_measure_is_off_until_asked_for_and_follows() -> None:
    there = Diagram(points(A=(1, 3), B=(0, 0), C=(4, 0)), (Polygon(("A", "B", "C")),))
    there = there.adding(angle("A", "B", "C"), Line("A", "C"))
    assert there.shapes[0] == Polygon(("A", "B", "C"))  # nothing is measured by itself
    side = geo.with_value(there, Ref(0, side=2), "measured", True)
    assert geo.item(side, Ref(0, side=2)) == Edge("4.2", measured=True)
    assert geo.item(side, Ref(0, side=1)) == Edge()  # one label at a time
    both = geo.with_value(side, Ref(1), "measured", True)
    both = geo.with_value(both, Ref(2), "measured", True)
    corner = both.shapes[1]
    assert isinstance(corner, Angle) and corner.label == "71.6°"
    moved = geo.move(both, ["A"], (-1, 0))
    corner = moved.shapes[1]
    assert isinstance(corner, Angle) and corner.label == "90°"
    assert geo.ref_note(moved, Ref(2)) == "5"
    large = geo.with_value(moved, Ref(1), "large", True).shapes[1]
    assert isinstance(large, Angle) and large.label == "270°"
    assert "side CA 5" in geo.description(moved)
    off = geo.with_value(moved, Ref(2), "measured", False)
    assert geo.item(off, Ref(2)) == Line("A", "C")


def test_a_typed_label_is_never_replaced() -> None:
    there = Diagram(points(A=(0, 0), B=(3, 0)), (Line("A", "B", Edge("x + 2")),))
    assert geo.with_value(there, Ref(0), "measured", True) == there
    assert geo.move(there, ["B"], (1, 0)).shapes == there.shapes
    bare = geo.with_value(there, Ref(0), "label", "")
    measured = geo.with_value(bare, Ref(0), "measured", True)
    assert geo.ref_note(measured, Ref(0)) == "3"
    typed = geo.with_value(measured, Ref(0), "label", "7")  # the student's own number
    assert geo.move(typed, ["B"], (1, 0)).shapes == (Line("A", "B", Edge("7")),)


def test_a_measure_agrees_with_what_is_drawn() -> None:
    rng = random.Random(2)
    for _ in range(300):
        places = [(rng.uniform(-9, 9), rng.uniform(-9, 9)) for _ in range(3)]
        there = Diagram(
            points(**dict(zip("ABC", places, strict=True))),
            (Line("A", "B", Edge(measured=True)), angle("A", "B", "C", measured=True)),
        )
        line, corner = there.shapes
        assert isinstance(line, Line) and isinstance(corner, Angle)
        a, b, c = places
        assert float(line.edge.label) == close(math.dist(a, b), abs=0.0501)
        cosine = upright(b, a, b, c)
        drawn = math.degrees(math.acos(max(-1, min(1, cosine))))
        assert float(corner.label[:-1]) == close(drawn, abs=0.0501)


# Stored, and as LaTeX


def test_it_comes_back_from_json() -> None:
    there = geo.with_value(whole(), Ref(0), "measured", True)
    assert Diagram.from_json(there.to_json()) == there
    lost = geo.move(there, ["P"], (-4, 3.8))
    assert _hidden(lost) and Diagram.from_json(lost.to_json()) == lost
    assert there.to_json() == Diagram.from_json(there.to_json()).to_json()


def test_one_from_before_is_stored_as_it_was() -> None:
    old = json.loads(FIELD.to_json())
    assert all("made" not in p for p in old["points"])
    assert "measured" not in FIELD.to_json()
    assert Diagram.from_json(FIELD.to_json()) == FIELD


@pytest.mark.parametrize(
    "rule",
    [
        "x",
        {},
        {"kind": "cube", "of": ["A", "B"]},
        {"kind": "midpoint", "of": ["A"]},
        {"kind": "midpoint", "of": ["A", "A"]},
        {"kind": "midpoint", "of": ["A", "Z"]},
        {"kind": "midpoint", "of": ["A", "M"]},  # itself
        {"kind": "midpoint", "of": ["A", "N"]},  # one that comes after it
        {"kind": "midpoint", "of": "AB"},
        {"kind": "midpoint", "of": ["A", "B"], "end": 2},
        {"kind": "tangent", "of": ["A", "B"], "circle": 7},
        {"kind": "tangent", "of": ["A", "B"], "circle": 0},  # a line
        {"kind": "tangent", "of": ["A", "B"], "circle": "0"},
    ],
)
def test_a_damaged_rule_leaves_a_free_point(rule: object) -> None:
    data = json.loads(Diagram(points(A=(0, 0), B=(2, 0)), (Line("A", "B"),)).to_json())
    data["points"] += [{"name": "M", "x": 1, "y": 5, "made": rule}, {"name": "N", "x": 3, "y": 3}]
    found = Diagram.from_json(json.dumps(data))
    assert found.point("M").made is None and found.at("M") == (1, 5)


def test_a_shape_that_is_left_out_does_not_move_a_tangent_to_another_circle() -> None:
    two = replace(FIELD, shapes=(*FIELD.shapes, Circle("A", 1.0)))
    there = made(Made.TANGENT, "P", 4, on=two).diagram
    data = json.loads(there.to_json())
    data["shapes"][0]["points"] = ["A", "gone"]
    found = Diagram.from_json(json.dumps(data))
    assert found.places() == there.places() and found.point("E").made is not None


def back(diagram: Diagram) -> Diagram:
    code = from_tikz(to_tikz(diagram))
    assert code.problems == () and code.remarks == ()
    return code.diagram


def test_the_latex_is_as_agreed() -> None:
    lines = to_tikz(whole()).split("\n")
    assert r"% needs \usetikzlibrary{angles, calc, quotes}" in lines
    text = "\n".join(lines)
    for said in (
        "(M) at ($(A)!0.5!(B)$);",
        "(E) at ($(A)!(P)!(B)$);",
        "at ($(P)+0.5*(B)-0.5*(A)$);",
        "at ($(P)-0.5*(B)+0.5*(A)$);",
        "at ($(A)!0.5!(B)!0.8!90:(B)$);",
        "at ($(A)!0.5!(B)!0.8!-90:(B)$);",
        "; % bisects A--B--C",
        "; % tangent from P to the circle at O, right",
        "; % tangent from P to the circle at O, left",
        "at (intersection of A--B and C--D);",
    ):
        assert said in text, said
    assert "calc" not in to_tikz(FIELD)
    only = to_tikz(made(Made.MEET, 0, 1).diagram)
    assert "usetikzlibrary" not in only  # TikZ has that one of its own


def test_latex_and_back_loses_nothing() -> None:
    there = whole()
    assert back(there) == there
    for ref in geo.listed(there):
        if not ref.point:
            there = geo.with_value(there, ref, "measured", True) if _can(there, ref) else there
    assert back(there) == there
    for by in ((-4, 3.8), (3, 3), (0, 0.5)):
        moved = geo.move(there, ["P"], by)
        assert back(moved) == moved
        assert ("% hidden: " in to_tikz(moved)) == bool(_hidden(moved))


def _can(diagram: Diagram, ref: Ref) -> bool:
    return isinstance(geo.item(diagram, ref), Edge | Line | Angle)


@pytest.mark.parametrize("seed", range(150))
def test_any_chain_of_constructions_comes_back_the_same(seed: int) -> None:
    """Made from what was made, moved about, some of it lost."""
    rng = random.Random(seed)
    there = Diagram(
        tuple(
            Point(n, rng.randint(-8, 8) / 2, rng.randint(-8, 8) / 2, rng.choice((n, "")))
            for n in "ABCDEF"
        )
    )
    there = there.adding(
        Line("A", "B"), Circle("C", 1), Circle("C", 2), Circle("D", 1.5), Polygon(("D", "E", "F"))
    )
    for _ in range(12):
        kind = rng.choice(tuple(Made))
        names = [p.name for p in there.points if not p.lost]
        clicks: list[str | int] = [*rng.sample(names, min(len(names), COUNTS[kind]))]
        if kind is Made.TANGENT:
            clicks[1] = rng.choice([i for i, s in there.seen() if isinstance(s, Circle)] or [0])
            if not isinstance(there.shapes[int(clicks[1])], Circle):
                continue
        there = made(kind, *clicks, on=there).diagram
        edges = [r for r in geo.listed(there) if not r.point and _can(there, r)]
        there = geo.with_value(there, rng.choice(edges), "measured", rng.random() < 0.8)
        name = rng.choice("ABCDEF")
        if rng.random() < 0.7:
            there = geo.move(there, [name], (rng.randint(-4, 4) / 2, rng.randint(-4, 4) / 2))
        if rng.random() < 0.2:
            there = geo.merged(there, name)
            if there.index_of(name) is None:
                break
    assert Diagram.from_json(there.to_json()) == there
    tried = back(there)
    assert tried.points == there.points
    assert tried.shapes == there.shapes


def test_latex_that_a_student_changes() -> None:
    there = made(Made.TANGENT, "P", 2).diagram
    there = there.adding(angle("E", "P", "F", measured=True))
    text = to_tikz(there).replace("(P) at (1,-3)", "(P) at (-7,2)")  # to the other side
    moved = from_tikz(text)
    assert moved.problems == ()
    after = geo.move(there, ["P"], (-8, 5))
    assert moved.diagram.places() == after.places() and moved.diagram.shapes == after.shapes
    # Without its comment the point is free, and a measure is a label.
    plain = from_tikz(
        "\n".join(line.split("; %")[0] + ";" * ("; %" in line) for line in text.split("\n"))
    )
    assert plain.problems == ()
    assert all(p.made is None for p in plain.diagram.points)
    corner = plain.diagram.shapes[-1]
    assert isinstance(corner, Angle) and corner.label and not corner.measured


def picture(*lines: str) -> str:
    head = (r"\coordinate (A) at (0,0);", r"\coordinate (B) at (4,0);")
    return "\n".join([r"\begin{tikzpicture}", *head, *lines, r"\end{tikzpicture}"])


def test_latex_as_others_write_it() -> None:
    code = from_tikz(
        picture(
            r"\draw (A) -- ($ (A)!.5!(B) $) -- (1,2);",
            r"\node[above] (C) at ($(A)!0.5!(B)$) {$C$};",
            r"\draw (C) -- (1,2);",
        )
    )
    assert code.problems == ()
    assert [p.name for p in code.diagram.points if p.made] == ["P1", "C"]
    assert code.diagram.at("P1") == (2, 0)


def test_only_a_number_is_measured_and_only_the_last_before_the_comment() -> None:
    def edges(line: str) -> list[Edge]:
        code = from_tikz(picture(r"\coordinate (C) at (0,3);", line))
        assert code.problems == ()
        return [s.edge for s in code.diagram.shapes if isinstance(s, Line)]

    assert edges(r"\draw (A) -- node[above] {9} (B); % measured") == [Edge("4", measured=True)]
    assert edges(r"\draw (A) -- node[above] {x} (B); % measured") == [Edge("x")]
    two = edges(r"\draw (B) -- node[below] {7} (A) -- node[left] {7} (C); % measured")
    assert [(e.label, e.measured) for e in two] == [("7", False), ("3", True)]
    assert edges(r"\draw (A) -- node[above] {50\% measured} (B);") == [Edge("50% measured")]


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (r"\coordinate (C) at ($(A)!0.25!(B)$);", "a place that is worked out"),
        (r"\coordinate (C) at ($(A)!0.5!(Z)$);", "uses the point (Z)"),
        (r"\coordinate (C) at ($(A)!0.5!(A)$);", "needs different points"),
        (r"\coordinate (C) at (intersection of A--B and B--A);", "needs different points"),
        (r"\draw (A) -- ++($(A)!0.5!(B)$);", "++ before a place"),
    ],
)
def test_what_is_not_supported_says_so(line: str, message: str) -> None:
    (problem,) = from_tikz(picture(line)).problems
    assert message in problem.message and problem.line == 4


def test_a_full_diagram_of_made_points_is_not_too_long() -> None:
    there = FIELD
    rng = random.Random(1)
    while len(there.points) < geo.MAX_POINTS - 3 and len(there.shapes) < geo.MAX_SHAPES - 3:
        names = [p.name for p in there.points[:20]]
        pair = rng.sample(names, 3)
        there = made(rng.choice((Made.FOOT, Made.BISECTOR, Made.MIDPOINT)), *pair, on=there).diagram
    assert len(to_tikz(there)) < MAX_LENGTH


def test_the_pen_stays_as_it_was_for_the_other_tools() -> None:
    pen = Builder(Tool.LINE)
    pen.place(Diagram(), Spot(0, 0))
    placed = pen.place(Diagram(), Spot(1, 0))
    assert placed.diagram.shapes == (Line("A", "B"),)


def test_the_name_of_a_midpoint_keeps_off_the_label_of_its_side() -> None:
    there = Diagram(points(A=(1, 3), B=(0, 0), C=(4, 0)), (Polygon(("A", "B", "C")),))
    there = made(Made.MIDPOINT, "C", "A", on=there).diagram
    there = geo.with_value(there, Ref(0, side=2), "measured", True)
    way = geo.DIRECTIONS[geo.auto_sides(there)["M"]]
    label = geo.label_way(there.at("C"), there.at("A"), outside=True, flip=False)
    assert way[0] * label[0] + way[1] * label[1] < 0 or way == (-1, -1)


def test_a_name_keeps_off_a_line_that_was_made_through_its_point() -> None:
    there = Diagram(points(A=(1, 3), B=(0, 0), C=(4, 0), P=(6, 2)), (Polygon(("A", "B", "C")),))
    there = made(Made.BISECTOR, "A", "C", on=there).diagram
    there = made(Made.PARALLEL, "P", "A", "B", on=there).diagram
    sides = geo.auto_sides(there)
    for name, (a, b) in (("M", ("A", "C")), ("P", ("A", "B"))):
        x, y = geo.DIRECTIONS[sides[name]]
        across, up = there.at(b)[0] - there.at(a)[0], there.at(b)[1] - there.at(a)[1]
        size = math.hypot(x, y) * math.hypot(across, up)
        along = abs(x * across + y * up) / size
        line = along if name == "P" else math.sqrt(1 - min(along, 1) ** 2)
        assert line < 0.9  # not along the line that goes through it


def test_each_step_says_what_to_click() -> None:
    builder = Builder()
    builder.build(Made.FOOT)
    assert builder.step(FIELD) == "1 of 2: click the point it starts from"
    builder.place(FIELD, Spot(*FIELD.at("C"), "C"))
    assert builder.step(FIELD) == "2 of 2: click the line"
    builder.place(FIELD, Spot(*FIELD.at("A"), "A"))
    assert builder.step(FIELD) == "2 of 2: click the other point of that line"
    assert builder.step_back() and builder.step(FIELD) == "2 of 2: click the line"
    assert builder.step_back() and not builder.step_back()
    builder.build(Made.ANGLE)
    assert builder.step(FIELD) == "Click inside a corner"
    builder.place(FIELD, Spot(*FIELD.at("A"), "A"))
    assert builder.step(FIELD) == "Click the corner"


@pytest.mark.parametrize("kind", list(Made))
def test_with_nothing_to_build_on_it_says_what_to_draw(kind: Made) -> None:
    builder, empty = Builder(), Diagram()
    builder.build(kind)
    wanted = builder.step(empty)
    assert wanted.startswith("Draw ") and wanted.endswith(" first")
    placed = builder.place(empty, Spot(0, 0))
    assert (placed.diagram, placed.message, builder.spots) == (empty, wanted, [])
    assert builder.missing(FIELD) == ""
