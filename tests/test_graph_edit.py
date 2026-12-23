"""The graph sketcher's undo history (task 8.10)."""

from __future__ import annotations

from dataclasses import replace

from notes_helper.core.graph import Graph, GraphLine, View
from notes_helper.core.graph_edit import PAUSE, GraphSession, Sketch


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def session() -> tuple[GraphSession, Clock]:
    clock = Clock()
    return GraphSession(Sketch(Graph((GraphLine(""),))), clock), clock


def type_in(edit: GraphSession, text: str) -> None:
    for end in range(1, len(text) + 1):
        edit.change(edit.graph.with_text(0, text[:end]), "line 0")


def test_typing_is_one_step_until_a_pause() -> None:
    edit, clock = session()
    type_in(edit, "y = x")
    clock.now += PAUSE + 1
    edit.change(edit.graph.with_text(0, "y = x^2"), "line 0")
    assert edit.undo() and edit.graph.lines[0].text == "y = x"
    assert edit.undo() and edit.graph.lines[0].text == ""
    assert not edit.undo() and edit.redo() and edit.redo() and not edit.redo()
    assert edit.graph.lines[0].text == "y = x^2"


def test_two_colours_in_a_row_are_two_steps() -> None:
    edit, _ = session()
    for colour in ("red", "green"):
        line = replace(edit.graph.lines[0], colour=colour)
        edit.change(edit.graph.with_line(0, line))
    edit.undo()
    assert edit.graph.lines[0].colour == "red"


def test_moving_the_plane_is_no_step_and_undo_keeps_it() -> None:
    edit, _ = session()
    type_in(edit, "y = x")
    assert edit.move(View(0, 4, 0, 3)) and not edit.move(View(0, 4, 0, 3))
    edit.undo()
    assert edit.graph.view == View(0, 4, 0, 3) and edit.graph.lines[0].text == ""


def test_undo_after_the_axes_were_set_restores_them() -> None:
    edit, _ = session()
    edit.change(replace(edit.graph, view=View(0, 100, 0, 1)), "axes")
    edit.undo()
    assert edit.graph.view == View()


def test_undo_brings_back_the_graph_before_another_was_opened() -> None:
    edit, _ = session()
    type_in(edit, "y = x")
    edit.move(View(0, 4, 0, 3))
    mine = edit.sketch
    edit.show(Sketch(Graph((GraphLine("y = 5"),)), 7))
    assert edit.sketch.saved_id == 7
    edit.undo()
    assert edit.sketch == mine
    edit.redo()
    assert edit.sketch.saved_id == 7


def test_undo_past_a_save_still_belongs_to_the_saved_graph() -> None:
    edit, _ = session()
    edit.show(Sketch(Graph((GraphLine("y = 1"),)), 3))
    type_in(edit, "y = 2")
    edit.saved_as(9)  # Save as new
    edit.undo()
    assert edit.graph.lines[0].text == "y = 1" and edit.sketch.saved_id == 9
    edit.undo()
    assert edit.sketch.saved_id is None  # the graph before that one never was
