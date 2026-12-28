"""Geometry diagrams (task 9.25): the points and what is joined to them, how they are moved,
snapped, found and said, and the tools that make them."""

from __future__ import annotations

import json
import math
from dataclasses import replace

import pytest

from notes_helper.core import geometry as geo
from notes_helper.core.chart import Chart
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
    Pen,
    Point,
    Polygon,
    Ref,
    Side8,
    Sign,
    Spot,
    Tool,
    angle,
)
from notes_helper.core.geometry_edit import PAUSE, DiagramSession
from notes_helper.core.graph import Graph, LineStyle

A, B, C = Point("A", 0, 3, "A"), Point("B", 0, 0, "B"), Point("C", 4, 0, "C")
SIDES = (Edge("3 cm"), Edge("4 cm"), Edge("5 cm"))
TRIANGLE = Diagram(
    (A, B, C),
    (
        Polygon(("A", "B", "C"), SIDES),
        angle("A", "B", "C", sign=Sign.RIGHT),
        angle("A", "C", "B", label="θ"),
    ),
)
CIRCLE = Diagram((Point("O", 0, 0, "O"),), (Circle("O", 2),))


def click(pen: Pen, diagram: Diagram, *places: tuple[float, float]) -> geo.Placed:
    placed = geo.Placed(diagram)
    for at in places:
        placed = pen.place(placed.diagram, geo.snapped(placed.diagram, at, 0.1), at)
    return placed


# Stored


def test_it_comes_back_from_json() -> None:
    all_kinds = Diagram(
        (*TRIANGLE.points, Point("T1", 1.5, -2, "given", False, Side8.CENTRE, "red")),
        (
            *TRIANGLE.shapes,
            Line("A", "C", Edge("x", True, Mark.TWO), Arrow.BOTH, LineStyle.DASHED, "green"),
            Circle("B", 2.5, Fill.ONLY, LineStyle.DOTTED, "red"),
            Arc("C", 1, 30, 120),
            angle("A", "B", "C", label="y", sign=Sign.THREE, large=True, fill=False, colour="red"),
        ),
    )
    text = all_kinds.to_json()
    assert Diagram.from_json(text) == all_kinds
    assert geo.KEY in json.loads(text)
    for other in (Graph().to_json(), Chart().to_json()):
        assert geo.KEY not in json.loads(other)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "{}",
        '{"geometry": 1, "points": 3, "shapes": {}}',
        '{"geometry": 1, "points": [{"name": "A"}, {"name": "(", "x": 1, "y": 1}, 7]}',
        '{"geometry": 1, "points": [{"name": "A", "x": 1e999, "y": 0}]}',
        '{"geometry": 1, "shapes": [{"kind": "line", "points": ["A", "B"]}, {"kind": "cube"}]}',
    ],
)
def test_a_damaged_one_still_opens(text: str) -> None:
    assert Diagram.from_json(text) == Diagram()


def test_a_shape_whose_point_is_gone_is_left_out() -> None:
    data = json.loads(TRIANGLE.to_json())
    del data["points"][0]
    assert Diagram.from_json(json.dumps(data)) == Diagram((B, C))


# Moved


def test_moving_a_point_moves_all_that_is_joined_to_it() -> None:
    moved = geo.move(TRIANGLE, ["A"], (1, 1))
    assert moved.at("A") == (1, 4) and moved.points[1:] == (B, C)
    assert moved.shapes == TRIANGLE.shapes  # they hold its name, so they go along
    start, size = geo.turn(moved.shapes[2], moved.places())  # type: ignore[arg-type]
    assert size == pytest.approx(math.degrees(math.atan2(4, 3)))
    assert start == pytest.approx(180 - size)


def test_an_angle_stays_the_smaller_or_the_larger_one_when_its_corner_turns_over() -> None:
    small, large = angle("A", "B", "C"), angle("A", "B", "C", large=True)
    for by in ((0, 0), (0, -6), (-3, -5), (2, -3.5)):
        places = geo.move(TRIANGLE, ["A"], by).places()
        inner, outer = geo.turn(small, places), geo.turn(large, places)
        assert inner[1] <= 180 <= outer[1] and inner[1] + outer[1] == pytest.approx(360)


def test_two_points_in_one_place_become_one() -> None:
    lines = Diagram((A, B, C, Point("D", 0, 3)), (Line("A", "B"), Line("D", "C"), Line("D", "B")))
    done = geo.merged(lines, "D")
    assert [p.name for p in done.points] == ["A", "B", "C"]
    assert done.shapes == (Line("A", "B"), Line("A", "C"))  # the third was the first again


def test_a_shape_is_never_folded_onto_itself() -> None:
    folded = geo.move(TRIANGLE, ["A"], (0, -3))
    assert geo.merged(folded, "A") == folded


def test_deleting_a_point_takes_what_is_joined_to_it() -> None:
    more = replace(TRIANGLE, shapes=(*TRIANGLE.shapes, Line("A", "B")))
    assert geo.without(more, Ref(2, point=True)) == Diagram((A, B), (Line("A", "B"),))
    assert geo.without(more, Ref(0)).points == more.points
    assert Polygon not in map(type, geo.without(more, Ref(0, side=1)).shapes)


def test_a_new_label_renames_the_point_everywhere() -> None:
    named = geo.renamed(TRIANGLE, 0, " P ")
    assert named.points[0] == replace(A, name="P", label="P")
    assert named.shapes[0].joined == ("P", "B", "C")
    assert geo.is_sound(named.shapes[2], ["P", "B", "C"])
    for label in ("B", "", "the top", "$x_1$"):  # taken, or no name for LaTeX
        kept = geo.renamed(TRIANGLE, 0, label)
        assert kept.points[0] == replace(A, label=label) and kept.shapes == TRIANGLE.shapes


# Names and words


def test_a_new_point_takes_the_next_free_letter() -> None:
    assert geo.free_name(Diagram((A, C))) == "B"
    letters = Diagram(tuple(Point(c, 0, 0) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"))
    assert geo.free_name(letters) == "A1"


def test_the_list_has_each_shape_after_its_points() -> None:
    names = [geo.ref_name(TRIANGLE, r) for r in geo.listed(TRIANGLE)]
    assert names == [
        *("Point A", "Point B", "Point C", "Triangle ABC", "Side AB", "Side BC", "Side CA"),
        *("Angle ABC", "Angle ACB"),
    ]
    notes = [geo.ref_note(TRIANGLE, r) for r in geo.listed(TRIANGLE)]
    assert notes == ["", "", "", "", "3 cm", "4 cm", "5 cm", "right", "θ"]


def test_it_is_said_in_words_and_never_measured() -> None:
    said = geo.description(TRIANGLE)
    assert said == (
        "Diagram: triangle ABC; side AB 3 cm; side BC 4 cm; side CA 5 cm; "
        "angle ABC, right angle; angle ACB θ"
    )
    bare = Diagram((A, B), (Line("A", "B", arrow=Arrow.END, style=LineStyle.DASHED),))
    assert geo.description(bare) == "Diagram: line AB, arrow at its end, dashed"
    assert geo.description(Diagram()) == "Empty diagram"
    assert not any(c.isdigit() for c in geo.description(CIRCLE))


# Where names and labels go


def test_names_keep_away_from_the_lines() -> None:
    sides = geo.auto_sides(TRIANGLE)
    assert sides["B"] is Side8.BELOW_LEFT and sides["C"] in (Side8.RIGHT, Side8.BELOW_RIGHT)
    on_edge = replace(CIRCLE, points=(*CIRCLE.points, Point("P", 2, 0, "P")))
    assert geo.auto_sides(on_edge) == {"O": Side8.ABOVE, "P": Side8.RIGHT}
    middle = Diagram((A, B, Point("M", 0, 1.5)), (Line("A", "M"), Line("M", "B")))
    assert geo.auto_sides(middle)["M"] in (Side8.LEFT, Side8.RIGHT)


def test_a_label_is_outside_a_polygon_whichever_way_it_goes_round() -> None:
    for names in (("A", "B", "C"), ("C", "B", "A")):
        shape = Polygon(names)
        places = TRIANGLE.places()
        left = geo.turns_left(places[n] for n in names)
        for a, b in shape.sides():
            way = geo.label_way(places[a], places[b], outside=left, flip=False)
            middle = [(places[a][i] + places[b][i]) / 2 for i in (0, 1)]
            assert math.dist((middle[0] + way[0], middle[1] + way[1]), (4 / 3, 1)) > math.dist(
                middle, (4 / 3, 1)
            )


def test_the_label_of_a_line_is_above_it() -> None:
    assert geo.label_way((0, 0), (2, 0), outside=None, flip=False) == (0, 1)
    assert geo.label_way((2, 0), (0, 0), outside=None, flip=False)[1] == 1
    assert geo.label_way((0, 0), (0, 2), outside=None, flip=False)[0] == -1
    assert geo.label_way((0, 2), (0, 0), outside=None, flip=True)[0] == 1


# Found and snapped


def test_what_is_under_the_pointer() -> None:
    def at(x: float, y: float) -> str | None:
        ref = geo.hit(TRIANGLE, (x, y), 0.1)
        return geo.ref_name(TRIANGLE, ref) if ref is not None else None

    assert at(0.05, 2.95) == "Point A"
    assert at(0.02, 1.5) == "Side AB"
    assert at(3.6, 0.12) == "Angle ACB"
    assert at(1.2, 1.2) == "Triangle ABC"
    assert at(5, 5) is None
    assert geo.hit(CIRCLE, (2.05, 0), 0.1) == Ref(0) and geo.hit(CIRCLE, (1, 0), 0.1) is None


def test_a_click_snaps_to_points_circles_and_the_grid() -> None:
    assert geo.snapped(TRIANGLE, (3.92, 0.05), 0.2) == Spot(4, 0, "C")
    assert geo.snapped(TRIANGLE, (2.2, 1.7), 0.1) == Spot(2, 1.5)
    assert geo.snapped(TRIANGLE, (2.2, 1.7), 0.1, snap=False) == Spot(2.2, 1.7)
    on = geo.snapped(CIRCLE, (1.63, -1.18), 0.1)
    assert on == Spot(1.6, -1.2, on_circle=True)  # a round place on the circle
    other = geo.snapped(CIRCLE, (0.7, 1.9), 0.1)
    assert other.on_circle and math.hypot(*other.at) == pytest.approx(2, abs=0.001)


def test_the_arrow_keys_reach_a_circle_and_leave_it_again() -> None:
    at, seen = -1.6, []
    for _ in range(8):
        at = geo.stepped(at, 1, 0.5)
        seen.append(geo.key_spot(CIRCLE, (at, -1.2), True, 0.5))
    assert [s.x for s in seen] == [-1.6, -1, -0.5, 0, 0.5, 1, 1.6, 2]
    assert [s.on_circle for s in seen] == [True, *[False] * 5, True, False]


# The tools


def test_a_triangle_is_closed_on_its_first_point() -> None:
    pen = Pen(Tool.POLYGON)
    half = click(pen, Diagram(), (0, 3), (0, 0), (4, 0))
    assert half.diagram == Diagram() and half.ref is None  # nothing yet, so Escape leaves none
    assert [p.name for p in pen.preview(Diagram(), None).points] == ["A", "B", "C"]
    done = click(pen, half.diagram, (0, 3))
    assert done.diagram == Diagram((A, B, C), (Polygon(("A", "B", "C")),)) and done.ref == Ref(0)


def test_a_line_joins_the_points_that_are_there() -> None:
    done = click(Pen(Tool.LINE), TRIANGLE, (0, 0), (2, 1.5))
    assert done.diagram.shapes[-1] == Line("B", "D")
    assert done.diagram.at("D") == (2, 1.5) and done.ref == Ref(3)


def test_a_click_twice_in_one_place_makes_nothing() -> None:
    pen = Pen(Tool.LINE)
    assert click(pen, Diagram(), (1, 1), (1, 1)) == geo.Placed(Diagram())
    assert pen.stop() and not pen.stop()


def test_a_circle_and_an_arc_have_one_point() -> None:
    circle = click(Pen(Tool.CIRCLE), Diagram(), (0, 0), (2, 0)).diagram
    assert circle.shapes == (Circle("A", 2),) and len(circle.points) == 1
    for ends in (((2, 0), (0, 1)), ((0, 2), (1, 0))):  # the short way, from either end
        arc = click(Pen(Tool.ARC), Diagram(), (0, 0), *ends).diagram
        assert arc.shapes == (Arc("A", 2, 0, 90),) and len(arc.points) == 1


def test_an_angle_is_made_inside_a_corner_or_on_three_points() -> None:
    plain = replace(TRIANGLE, shapes=TRIANGLE.shapes[:1])
    inside = click(Pen(Tool.ANGLE), plain, (3.3, 0.2)).diagram
    assert inside.shapes[-1] == angle("A", "C", "B")
    three = click(Pen(Tool.ANGLE), plain, (4, 0), (0, 0), (0, 3)).diagram
    assert three.shapes[-1] == angle("A", "B", "C")
    outside = click(Pen(Tool.ANGLE), plain, (6, 6))
    assert outside.diagram == plain and "corner" in outside.message


def test_words_are_a_point_with_no_dot() -> None:
    done = click(Pen(Tool.TEXT), TRIANGLE, (2, 4))
    point = done.diagram.points[-1]
    assert point.is_text and point.label == geo.NEW_TEXT and done.ref == Ref(3, point=True)
    assert geo.ref_name(done.diagram, Ref(3, point=True)) == "Text “Text”"


def test_there_is_a_limit_and_it_says_so() -> None:
    full = Diagram(tuple(Point(f"P{i}", i, 0) for i in range(geo.MAX_POINTS)))
    done = click(Pen(Tool.POINT), full, (0, 9))
    assert done.diagram == full and str(geo.MAX_POINTS) in done.message
    many = Diagram((A, B), (Line("A", "B"),) * geo.MAX_SHAPES)
    done = click(Pen(Tool.LINE), many, (0, 0), (0, 3))
    assert done.diagram == many and str(geo.MAX_SHAPES) in done.message


def test_values_go_to_what_is_selected() -> None:
    side = geo.with_value(TRIANGLE, Ref(0, side=2), "label", "x")
    assert isinstance(side.shapes[0], Polygon) and side.shapes[0].edges[2] == Edge("x")
    red = geo.with_value(side, Ref(0), "colour", "red")
    assert red.shapes[0].colour == "red"
    right = geo.with_value(red, Ref(2), "sign", Sign.TWO)
    assert isinstance(right.shapes[2], Angle) and right.shapes[2].sign is Sign.TWO
    line = geo.with_value(Diagram((A, B), (Line("A", "B"),)), Ref(0), "mark", Mark.ONE)
    assert line.shapes == (Line("A", "B", Edge(mark=Mark.ONE)),)


# Undo


def test_a_drag_is_one_step_however_long_it_takes() -> None:
    now = [0.0]
    session = DiagramSession(TRIANGLE, lambda: now[0])
    for step in range(1, 6):
        now[0] += PAUSE * 2
        session.change(geo.move(TRIANGLE, ["A"], (step, 0)), "drag", held=True)
    session.end_step()
    assert session.undo() and session.diagram == TRIANGLE and not session.can_undo
    assert session.redo() and session.diagram.at("A") == (5, 3)


def test_a_drag_back_to_where_it_began_is_no_step() -> None:
    session = DiagramSession(TRIANGLE)
    session.change(geo.move(TRIANGLE, ["A"], (1, 0)), "drag", held=True)
    session.change(TRIANGLE, "drag", held=True)
    assert not session.can_undo


def test_typing_is_one_step_until_a_pause() -> None:
    now = [0.0]
    session = DiagramSession(TRIANGLE, lambda: now[0])
    for text in ("x", "xy"):
        session.change(geo.with_value(session.diagram, Ref(2), "label", text), "label")
    now[0] += PAUSE + 1
    session.change(geo.with_value(session.diagram, Ref(2), "label", "xyz"), "label")
    assert session.undo() and geo.ref_note(session.diagram, Ref(2)) == "xy"
    assert session.undo() and session.diagram == TRIANGLE


def test_a_box_holds_only_what_is_wholly_in_it() -> None:
    points = (Point("A", 0, 0, "A"), Point("B", 4, 0, "B"), Point("C", 0, 3, "C"))
    diagram = Diagram(points, (Line("A", "B"), Circle("A", 1), Arc("A", 2, 0, 90), angle(*"BAC")))
    a, b, c = (Ref(i, point=True) for i in range(3))
    line, ring, arc, corner = (Ref(i) for i in range(4))
    for start, end, found in (
        ((-1, -1), (1, 1), {a, ring, corner}),
        ((2, 2), (0, 0), {a, arc, corner}),  # from any corner of it
        ((-0.1, -0.1), (0.3, 0.3), {a}),  # the sign of the angle is larger
        ((-0.4, 0.4), (4.4, -0.4), {a, b, line}),
        ((-9, -9), (9, 9), {a, b, c, line, ring, arc, corner}),
        ((5, 5), (6, 6), set()),
    ):
        assert set(geo.inside(diagram, start, end)) == found, (start, end)


def test_several_are_taken_out_at_once() -> None:
    points = tuple(Point(n, i, 0, n) for i, n in enumerate("ABCD"))
    lines = (Line("A", "B"), Line("B", "C"), Line("C", "D"))
    diagram = Diagram(points, lines)
    refs = [Ref(0, point=True), Ref(2), Ref(3, point=True)]
    assert geo.without_all(diagram, refs) == Diagram(points[1:3], (lines[1],))
    for ref in geo.listed(diagram):
        assert geo.without_all(diagram, [ref]) == geo.without(diagram, ref)
