"""Concept map boards without a database (task 8.11): edits, undo, Tidy, the way from card to
card, and the text of an export."""

from __future__ import annotations

import math

import pytest

from notes_helper.core.board import (
    GAP_BELOW,
    MERGE_PAUSE,
    Arrow,
    Board,
    BoardError,
    BoardHistory,
    Box,
    Card,
    Line,
    PlacedRow,
    Way,
    board_from,
    bounds,
    box_of,
    card_name,
    export_forest,
    free_place,
    line_text,
    name_of,
    nearest_card,
    next_card,
    tidied,
)
from notes_helper.core.markdown import to_markdown
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table

SIZE = (160.0, 50.0)


def _size(_card_id: int) -> tuple[float, float]:
    return SIZE


def _board(*lines: tuple[int, int], cards: int = 4) -> Board:
    return Board(
        "Cells",
        tuple(Card(i, 200.0 * i, 0.0, f"card {i}") for i in range(1, cards + 1)),
        tuple(Line(a, b) for a, b in lines),
    )


def _row(node_id: int = 9, text: str = "Mitochondria", **more: object) -> PlacedRow:
    values: dict[str, object] = {"type": NodeType.HEADING, "source_page": 3, **more}
    return PlacedRow(node_id, 1, "Lecture 1", content=text, **values)  # type: ignore[arg-type]


# Edits


def test_cards_arrive_without_lines() -> None:
    board = _board().with_cards([Card(5, 1.26, 2, source=9), Card(6, 0, 0, source=10)])
    assert board.lines == ()
    assert board[5].x == 1.3 and not board[5].own and board.sources() == {9, 10}


def test_a_card_cannot_be_added_twice() -> None:
    with pytest.raises(BoardError):
        _board().with_cards([Card(1, 0, 0)])


def test_only_an_own_card_has_text_to_change() -> None:
    board = _board().with_cards([Card(5, 0, 0, source=9)])
    assert board.with_text(1, "new")[1].text == "new"
    with pytest.raises(BoardError):
        board.with_text(5, "new")
    with pytest.raises(BoardError):
        board.with_text(99, "new")


def test_moving_keeps_the_other_cards_and_the_lines() -> None:
    board = _board((1, 2)).moved_by([1, 1, 3], 10, -5)
    assert [(c.x, c.y) for c in board.cards] == [(210, -5), (400, 0), (610, -5), (800, 0)]
    assert board.lines == (Line(1, 2),)


def test_joining_makes_one_plain_line_between_two_cards() -> None:
    board = _board().joined(1, 2)
    assert board.lines == (Line(1, 2, "", Arrow.NONE),)
    assert board.joined(1, 2) is board and board.joined(2, 1) is board
    assert board.between(2, 1) == board.between(1, 2) == Line(1, 2)
    with pytest.raises(BoardError):
        board.joined(1, 1)
    with pytest.raises(BoardError):
        board.joined(1, 99)


def test_a_line_takes_a_label_and_an_arrow() -> None:
    board = _board((1, 2), (2, 3)).with_line(Line(2, 3, "  makes \n energy ", Arrow.TO))
    assert board.lines == (Line(1, 2), Line(2, 3, "makes energy", Arrow.TO))
    with pytest.raises(BoardError):
        board.with_line(Line(1, 4))


def test_arrows_go_round() -> None:
    arrow, seen = Arrow.NONE, []
    for _ in Arrow:
        seen.append(arrow)
        arrow = arrow.next
    assert arrow is Arrow.NONE and set(seen) == set(Arrow)


def test_removing_a_card_takes_its_lines_and_nothing_else() -> None:
    board = _board((1, 2), (2, 3), (3, 4))
    left = board.without([2])
    assert left.ids() == [1, 3, 4] and left.lines == (Line(3, 4),)
    assert board.without([], [(1, 2)]).ids() == [1, 2, 3, 4]
    assert board.without([], [(1, 2)]).lines == (Line(2, 3), Line(3, 4))
    assert board.without([99]) is board


def test_a_blank_title_changes_nothing() -> None:
    board = _board()
    assert board.renamed("   ") is board
    assert board.renamed(" Cell \n energy ").title == "Cell energy"


def test_a_deleted_row_can_be_kept_as_an_own_card() -> None:
    board = Board("B", (Card(1, 0, 0), Card(5, 9, 9, source=9)), (Line(1, 5),))
    kept = board.kept_own(5, _row(deleted=True))
    assert kept[5] == Card(5, 9, 9, "Mitochondria") and kept.lines == board.lines
    equation = board.kept_own(5, _row(text=r"\frac{a}{b}", type=NodeType.EQUATION))
    assert equation[5].type is NodeType.EQUATION
    with pytest.raises(BoardError):
        equation.with_text(5, "a")  # its LaTeX is not a line of text
    assert kept.kept_own(5, _row()) is kept


# In a note


def test_a_board_goes_into_nodes_and_back() -> None:
    board = Board(
        "B",
        (Card(3, 1.5, -2, "own"), Card(4, 7, 8, source=9)),
        (Line(3, 4, "is", Arrow.BOTH),),
    )
    nodes = board.nodes(12)
    assert [(n.id, n.note_id, n.content, n.position) for n in nodes] == [
        (3, 12, "own", 0),
        (4, 12, "", 1),  # search finds the row in its own note, not here
    ]
    assert board_from("B", reversed(nodes), board.layout()) == board


def test_a_line_to_a_card_that_is_gone_is_dropped_on_reading() -> None:
    board = _board((1, 2), (2, 3))
    nodes = [n for n in board.nodes(1) if n.id != 1]
    assert board_from("B", nodes, board.layout()).lines == (Line(2, 3),)


# Places


def test_a_free_place_never_covers_a_card() -> None:
    taken: list[Box] = []
    for _ in range(30):
        x, y = free_place((0, 0), SIZE, taken)
        box = (x - 80, y - 25, x + 80, y + 25)
        assert not any(
            box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in taken
        )
        taken.append(box)
    assert free_place((5000, 0), SIZE, taken) == (5000, 0)


def test_the_arrows_go_to_the_nearest_card_that_way() -> None:
    board = Board(
        "B",
        (
            Card(1, 0, 0),
            Card(2, 300, 10),  # straight ahead
            Card(3, 200, 220),  # nearer across, but far aside
            Card(4, 0, 400),
            Card(5, -100, 0),
        ),
    )
    assert next_card(board, 1, Way.RIGHT) == 2
    assert next_card(board, 1, Way.LEFT) == 5
    assert next_card(board, 1, Way.DOWN) == 4
    assert next_card(board, 1, Way.UP) is None
    assert next_card(board, 5, Way.LEFT) is None


def test_the_nearest_card_to_a_place() -> None:
    assert nearest_card(_board(), (610, 40)) == 3
    assert nearest_card(Board(), (0, 0)) is None


# Tidy as mind map


def _overlaps(board: Board) -> bool:
    boxes = [box_of(card, SIZE) for card in board.cards]
    return any(
        a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
        for i, a in enumerate(boxes)
        for b in boxes[i + 1 :]
    )


def test_tidy_lays_the_map_out_around_the_chosen_card() -> None:
    board = _board((1, 2), (1, 3), (4, 1), (1, 5), (2, 6), (2, 7), (7, 8), cards=8)
    tidy = tidied(board, 1, _size)
    assert (tidy[1].x, tidy[1].y) == (board[1].x, board[1].y)
    assert not _overlaps(tidy)
    centre = tidy[1].x
    sides = {i: tidy[i].x > centre for i in (2, 3, 4, 5)}
    assert set(sides.values()) == {True, False}  # on both sides
    for parent, child in ((2, 6), (2, 7), (7, 8)):  # further out, on the same side
        out = tidy[child].x - tidy[parent].x
        assert out > 0 if tidy[parent].x > centre else out < 0
    assert tidy.lines == board.lines and [c.text for c in tidy.cards] == [
        c.text for c in board.cards
    ]
    assert tidied(tidy, 1, _size) == tidy  # doing it again changes nothing


def test_tidy_follows_lines_that_make_a_loop() -> None:
    tidy = tidied(_board((1, 2), (2, 3), (3, 1), (3, 4)), 1, _size)
    assert not _overlaps(tidy) and len(tidy.lines) == 4


def test_tidy_puts_unjoined_cards_below_and_leaves_them_as_they_were() -> None:
    board = _board((1, 2), (3, 4))
    tidy = tidied(board, 1, _size)
    laid = bounds(box_of(tidy[i], SIZE) for i in (1, 2))
    apart = bounds(box_of(tidy[i], SIZE) for i in (3, 4))
    assert laid is not None and apart is not None
    assert math.isclose(apart[1] - laid[3], GAP_BELOW, abs_tol=0.2)
    assert math.isclose(tidy[4].x - tidy[3].x, board[4].x - board[3].x, abs_tol=0.2)


def test_tidy_with_tall_and_wide_cards() -> None:
    board = _board((1, 2), (1, 3), (1, 4), (1, 5), (1, 6), cards=6)
    sizes = {i: (60.0 * i, 30.0 * i) for i in range(1, 7)}
    tidy = tidied(board, 1, sizes.__getitem__)
    boxes = [box_of(card, sizes[card.id]) for card in tidy.cards]
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


# Undo


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_every_edit_is_undone_and_redone() -> None:
    start = _board()
    history = BoardHistory(start)
    boards = [start]
    for label, change in (
        ("Move card", lambda b: b.moved_by([1], 5, 5)),
        ("Connect", lambda b: b.joined(1, 2)),
        ("Label", lambda b: b.with_line(Line(1, 2, "is", Arrow.TO))),
        ("Tidy as mind map", lambda b: tidied(b, 1, _size)),
        ("Remove", lambda b: b.without([2])),
        ("Rename board", lambda b: b.renamed("Other")),
    ):
        assert history.push(label, change(history.board))
        assert history.undo_label == label
        boards.append(history.board)
    for board in reversed(boards[:-1]):  # Tidy too is one step
        assert history.undo() == board
    assert not history.can_undo and not history.changed
    for board in boards[1:]:
        assert history.redo() == board
    assert not history.can_redo and history.changed


def test_an_edit_that_changes_nothing_is_no_step() -> None:
    history = BoardHistory(_board())
    assert not history.push("Move card", history.board.moved_by([1], 0, 0))
    assert not history.can_undo


def test_moves_with_the_arrows_join_into_one_step_until_a_pause() -> None:
    clock = Clock()
    history = BoardHistory(_board(), clock=clock)
    for _ in range(3):
        history.push("Move card", history.board.moved_by([1], 10, 0), merge=("move", 1))
        clock.now += MERGE_PAUSE / 2
    clock.now += MERGE_PAUSE
    history.push("Move card", history.board.moved_by([1], 10, 0), merge=("move", 1))
    history.push("Move card", history.board.moved_by([2], 10, 0), merge=("move", 2))
    assert history.undo()[2].x == 400
    assert history.undo()[1].x == 230
    assert history.undo()[1].x == 200


def test_undo_goes_back_past_a_save_and_a_card_that_returns_gets_a_new_id() -> None:
    history = BoardHistory(_board((1, 2)))
    history.push("Remove", history.board.without([1]))
    assert history.returning() == {}
    history.stored({})
    assert not history.changed and history.can_undo
    history.undo()
    back = history.returning()  # card 1 is not stored any more
    assert set(back) == {1} and back[1] < 0
    assert history.board.lines == (Line(back[1], 2),)
    history.stored({back[1]: 50})
    assert history.board.ids() == [50, 2, 3, 4] and not history.changed
    assert history.redo().ids() == [2, 3, 4]
    assert history.undo().lines == (Line(50, 2),)


def test_new_ids_are_never_used_twice() -> None:
    history = BoardHistory(Board("B", (Card(-3, 0, 0),)))
    assert history.new_id() == -4 and history.new_id() == -5


# What a card says, and the export


def test_the_name_of_a_card() -> None:
    assert card_name(NodeType.LINE, "a\n b") == "a b"
    assert card_name(NodeType.IMAGE, "") == "Picture"
    assert card_name(NodeType.TABLE, Table((("a", ""), ("b", "c"))).to_json()) == "a · b · c"
    assert card_name(NodeType.LINE, "word " * 40, 20).endswith("…")
    assert name_of(Card(1, 0, 0, source=9), {9: _row()}) == "Mitochondria"
    assert name_of(Card(1, 0, 0, source=9), {}) == "Deleted row"


def test_a_line_in_words() -> None:
    board = _board((1, 2))
    said = {
        arrow: line_text(board, Line(1, 2, "makes", arrow), {})
        for arrow in (Arrow.TO, Arrow.FROM, Arrow.BOTH)
    }
    assert said == {
        Arrow.TO: "card 1 → card 2: makes",
        Arrow.FROM: "card 2 → card 1: makes",
        Arrow.BOTH: "card 1 ↔ card 2: makes",
    }
    assert line_text(board, Line(1, 2), {}) == "card 1 \u2013 card 2"


def test_the_export_has_the_cards_then_the_lines() -> None:
    board = Board(
        "Cell energy",
        (Card(1, 0, 0, "ATP"), Card(2, 0, 0, source=9), Card(3, 0, 0, source=10)),
        (Line(2, 1, "makes", Arrow.TO), Line(1, 3)),
    )
    rows = {9: _row(), 10: _row(10, "Old row", source_page=None, deleted=True)}
    assert to_markdown(export_forest(board, rows)) == (
        "# Cell energy\n\n## Cards\n\n"
        "- ATP\n- Mitochondria (Lecture 1, page 3)\n"
        "- Old row (Lecture 1 (deleted from its note))\n\n"
        "## Lines\n\n- Mitochondria → ATP: makes\n- ATP \u2013 Old row\n"
    )
