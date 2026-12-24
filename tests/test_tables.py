"""Tables (task 6.9): the cell model, tree rules, undo, search, export and storage."""

from __future__ import annotations

import csv
import io
import sqlite3
from pathlib import Path

import pytest

from markdown_check import parser
from notes_helper.core import clipboard, toolbar
from notes_helper.core import tree as ops
from notes_helper.core.history import ChangeType, EditSession, SetContent
from notes_helper.core.markdown import to_markdown
from notes_helper.core.marks import Format
from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.reading import reading_stats
from notes_helper.core.search import find_matches
from notes_helper.core.table import (
    MAX_WIDTH,
    MIN_WIDTH,
    Table,
    Widths,
    clean_cell,
    node_text,
)
from notes_helper.core.tree import TableChildError, Tree, TreeError
from notes_helper.db import Repository, connect, migrate
from notes_helper.db.backup import DATABASE, apply_pending_restore, create_backup, stage_restore
from notes_helper.db.migrations import MIGRATIONS

NOTE = 1


def _node(
    node_id: int,
    type: NodeType = NodeType.LINE,
    content: str = "",
    parent_id: int | None = None,
    position: int = 0,
) -> Node:
    return Node(
        id=node_id,
        note_id=NOTE,
        parent_id=parent_id,
        position=position,
        type=type,
        content=content,
        style=Style(),
        source_page=None,
        image_path=None,
    )


GRID = Table((("Enzyme", "Optimum"), ("Pepsin", "pH 2"), ("Amylase", "pH 7")), header=True)


def _tree() -> Tree:
    """A heading, a table and a line after it, all at the top level."""
    return Tree(
        [
            _node(1, NodeType.HEADING, "Digestion"),
            _node(2, NodeType.TABLE, GRID.to_json(), position=1),
            _node(3, NodeType.LINE, "after", position=2),
        ]
    )


# The cell model


def test_json_round_trip_and_cell_text() -> None:
    again = Table.from_json(GRID.to_json())
    assert again == GRID
    assert GRID.cell_text() == "Enzyme\nOptimum\nPepsin\npH 2\nAmylase\npH 7"
    assert (GRID.row_count, GRID.column_count) == (3, 2)


def test_a_broken_value_reads_as_one_cell_never_an_error() -> None:
    assert Table.from_json("not json") == Table((("not json",),), header=False)
    ragged = Table.from_json('{"header": false, "rows": [["a"], ["b", "c"]]}')
    assert ragged.rows == (("a", ""), ("b", "c"))


def test_cells_keep_their_line_breaks_but_no_tabs() -> None:
    assert clean_cell("a\r\nb\tc\u2028d\n") == "a\nb c\nd\n"
    table = GRID.with_cell(1, 1, "pH\n1.5")
    assert table.cell(1, 1) == "pH\n1.5"
    assert Table.from_json(table.to_json()) == table
    for r, c, text in table.cells():  # a break in a cell is not taken for the next cell
        start = table.offset_of(r, c)
        assert table.cell_text()[start : start + len(text)] == text
        assert table.cell_at(start + len(text)) == (r, c, len(text))


def test_column_widths_are_kept_with_their_columns() -> None:
    assert GRID.widths == (None, None) and not GRID.sized
    assert "widths" not in GRID.to_json()  # as every table was stored before 8.12
    sized = GRID.with_widths((4.123, None))
    assert sized.sized and sized.widths == (4.12, None)
    assert Table.from_json(sized.to_json()) == sized
    assert sized.insert_column(0).widths == (None, 4.12, None)
    assert sized.remove_column(0).widths == (None,)
    assert sized.insert_row(1).with_cell(0, 0, "x").with_header(False).widths == sized.widths
    assert GRID.with_widths((0.1, 1000)).widths == (MIN_WIDTH, MAX_WIDTH)
    with pytest.raises(ValueError):
        GRID.with_widths((4,))


@pytest.mark.parametrize(
    ("widths", "read"),
    [
        ("[4]", (4.0, None)),
        ("[4, 5, 6]", (4.0, 5.0)),
        ('["4", true]', (None, None)),
        ("[NaN, 5]", (None, 5.0)),
        ('"wide"', (None, None)),
    ],
)
def test_widths_that_make_no_sense_count_as_not_sized(widths: str, read: Widths) -> None:
    table = Table.from_json(f'{{"header": true, "rows": [["a", "b"]], "widths": {widths}}}')
    assert table.rows == (("a", "b"),) and table.widths == read


def test_columns_share_the_room_a_sized_one_leaves() -> None:
    table = Table((("a", "b", "c"),))
    assert table.column_widths(600, 16) == [200, 200, 200]
    assert table.with_widths((5, None, None)).column_widths(600, 16) == [80, 260, 260]
    assert table.with_widths((5, 5, 5)).column_widths(600, 16) == [80, 80, 80]  # a small table
    assert table.column_widths(150, 16) == [112, 112, 112]  # too narrow: it scrolls
    assert Table((("a",),)).column_widths(60, 16) == [60]  # one column never needs to


def test_column_width_is_an_undo_step_of_its_own() -> None:
    commands = toolbar.set_table_widths(_tree(), 2, (4.0, None))
    assert [c.label for c in commands] == ["Column width"]
    after = commands[0].apply(_tree())
    assert Table.from_json(after[2].content) == GRID.with_widths((4.0, None))
    assert toolbar.set_table_widths(after, 2, (4.0, None)) == []
    assert toolbar.set_table_widths(after, 2, (4.0,)) == []


def test_cell_at_and_offset_of_agree() -> None:
    for r, c, _ in GRID.cells():
        offset = GRID.offset_of(r, c)
        assert GRID.cell_at(offset) == (r, c, 0)
        assert GRID.cell_at(offset + 2)[:2] == (r, c)
    assert GRID.cell_at(10_000) == (2, 1, len("pH 7"))


def test_rows_and_columns_are_added_and_removed() -> None:
    t = GRID.insert_row(1)
    assert t.rows[1] == ("", "") and t.row_count == 4
    assert t.remove_row(1) == GRID
    t = GRID.insert_column(2)
    assert t.rows[0] == ("Enzyme", "Optimum", "")
    assert t.remove_column(2) == GRID
    assert not GRID.with_header(False).header


def test_a_table_keeps_one_row_and_one_column() -> None:
    one = Table((("x",),))
    with pytest.raises(ValueError):
        one.remove_row(0)
    with pytest.raises(ValueError):
        one.remove_column(0)
    with pytest.raises(IndexError):
        GRID.insert_row(9)


# Tree rules: no children, moves as one unit


def test_nothing_can_go_under_a_table() -> None:
    tree = _tree()
    with pytest.raises(TableChildError):
        ops.insert(tree, _node(9), parent_id=2)
    with pytest.raises(TableChildError):
        ops.move(tree, 3, 2)
    with pytest.raises(TableChildError):
        ops.indent(tree, 3)  # the line's previous sibling is the table
    with pytest.raises(TableChildError):
        ops.insert_tree(tree, [_node(8, NodeType.TABLE, GRID.to_json()), _node(9, parent_id=8)])
    with pytest.raises(TableChildError):
        Tree([_node(2, NodeType.TABLE, GRID.to_json()), _node(3, parent_id=2)])


def test_a_table_is_never_split_merged_or_retyped() -> None:
    tree = _tree()
    with pytest.raises(TreeError):
        ops.split(tree, 2, 0, 9)
    with pytest.raises(TreeError):
        ops.merge(tree, 3, 2)
    with pytest.raises(TreeError):
        ops.merge(tree, 2, 1)
    with pytest.raises(TreeError):
        ops.change_type(tree, 2, NodeType.LINE)
    with pytest.raises(TreeError):
        ops.change_type(tree, 3, NodeType.TABLE)
    assert toolbar.set_type(tree, [2, 3], NodeType.HEADING) == [ChangeType(3, NodeType.HEADING)]


def test_a_table_moves_indents_and_deletes_as_one_unit() -> None:
    tree = _tree()
    moved = ops.indent(tree, 2)  # under the heading
    assert moved[2].parent_id == 1 and moved[2].content == GRID.to_json()
    assert ops.outdent(moved, 2)[2].parent_id is None
    assert 2 not in ops.drop_block(tree, 2)
    up = toolbar.move_up(tree, [2])[0].apply(tree)
    assert [n.id for n in up.children()] == [2, 1, 3]


def test_move_under_and_drop_never_offer_a_table() -> None:
    tree = _tree()
    assert 2 not in {t.node_id for t in toolbar.move_targets(tree, [3])}
    assert toolbar.drop_spot(tree, [3], 2, toolbar.DropPlace.INSIDE) is None
    assert toolbar.drop_spot(tree, [3], 2, toolbar.DropPlace.BEFORE) == (None, 1)


def test_typing_never_breaks_the_json_or_adds_formatting() -> None:
    tree = ops.set_content(_tree(), 2, "garbage", marks=((0, 3, "bold"),))  # type: ignore[arg-type]
    assert Table.from_json(tree[2].content).cell_text() == "garbage"
    assert tree[2].marks == ()
    assert toolbar.set_format(_tree(), [2], Format.BOLD) == []
    assert toolbar.set_highlight(_tree(), [2], Format.HIGHLIGHT_YELLOW) == []


# Undo: typing merges, each structural change is one step


def test_each_structural_change_is_one_undo_step() -> None:
    session = EditSession(_tree(), title="T", note_id=NOTE)
    history = session.history
    session.push_all("Insert row", toolbar.insert_table_row(session.tree, 2, 3))
    session.push_all("Insert column", toolbar.insert_table_column(session.tree, 2, 0))
    after = Table.from_json(session.tree[2].content)
    assert (after.row_count, after.column_count) == (4, 3)
    assert history.undo_label == "Insert column"
    history.undo()
    assert Table.from_json(session.tree[2].content).column_count == 2
    history.undo()
    assert Table.from_json(session.tree[2].content) == GRID


def test_typing_in_a_cell_is_undone_a_burst_at_a_time() -> None:
    session = EditSession(_tree(), title="T", note_id=NOTE)
    table = GRID
    for text in ("p", "pH", "pH 1"):
        table = table.with_cell(1, 1, text)
        session.push(SetContent(2, table.to_json()))
    assert Table.from_json(session.tree[2].content).cell(1, 1) == "pH 1"
    session.history.undo()
    assert Table.from_json(session.tree[2].content) == GRID


def test_no_change_for_a_node_that_is_not_a_table() -> None:
    tree = _tree()
    assert toolbar.insert_table_row(tree, 3, 0) == []
    assert toolbar.remove_table_row(tree, 2, 7) == []


def test_insert_makes_a_new_table_with_a_header_row() -> None:
    command = toolbar.new_node(_tree(), 3, -1, NodeType.TABLE)
    table = Table.from_json(command.node.content)
    assert table.header and (table.row_count, table.column_count) == (3, 3)
    assert command.label == "Insert table"
    assert dict(toolbar.INSERT_TYPES)[NodeType.TABLE] == "Table"


# Search, reading time, copies: the cell text, never the JSON


def test_search_finds_cell_text_not_the_json() -> None:
    forest = _tree().to_forest()
    matches = find_matches(forest, "pepsin")
    assert [(m.node_id, m.start) for m in matches] == [(2, GRID.offset_of(1, 0))]
    assert find_matches(forest, "rows") == []
    assert find_matches(forest, "header") == []


def test_reading_time_counts_cell_words() -> None:
    stats = reading_stats([TreeNode(_node(2, NodeType.TABLE, GRID.to_json()))])
    assert stats.words == len(node_text(_node(2, NodeType.TABLE, GRID.to_json())).split())


def test_copy_carries_the_table_and_plain_text_is_tab_separated() -> None:
    copied = clipboard.copy_rows(_tree(), [2], lambda _: None)
    assert copied is not None
    assert copied.nodes[0].content == GRID.to_json()
    assert clipboard.plain_text(copied) == "Enzyme\tOptimum\nPepsin\tpH 2\nAmylase\tpH 7\n"
    again = clipboard.from_json(clipboard.to_json(copied))
    assert again is not None
    nodes = clipboard.paste_nodes(
        again, note_id=NOTE, new_id=iter([-5]).__next__, picture=lambda _: None
    )
    assert nodes[0].type is NodeType.TABLE and nodes[0].content == GRID.to_json()


def test_a_cell_with_lines_is_quoted_for_spreadsheets() -> None:
    table = Table((("a", 'say "b"\nthen c'), ("1", "2")))
    row = clipboard.CopiedNode(1, None, NodeType.TABLE, table.to_json(), Style(), (), None, None)
    text = clipboard.plain_text(clipboard.Copied(NOTE, (row,)))
    assert text == 'a\t"say ""b""\nthen c"\n1\t2\n'
    assert list(csv.reader(io.StringIO(text), delimiter="\t")) == [list(r) for r in table.rows]


# Markdown export


def _render(forest: list[TreeNode]) -> str:
    return str(parser().render(to_markdown(forest)))


def test_markdown_writes_a_valid_pipe_table() -> None:
    table = Table((("a | b", "*c*"), ("1", "")), header=True)
    text = to_markdown([TreeNode(_node(2, NodeType.TABLE, table.to_json()))])
    assert text == "| a \\| b | \\*c\\* |\n| --- | --- |\n| 1 |  |\n"
    html = _render([TreeNode(_node(2, NodeType.TABLE, table.to_json()))])
    assert "<th>a | b</th>" in html and "<th>*c*</th>" in html
    assert "<td>1</td>" in html and html.count("<tr>") == 2


def test_markdown_keeps_the_lines_of_a_cell() -> None:
    table = Table((("a", "b"), ("one\n# two | x", "2")), header=True)
    text = to_markdown([TreeNode(_node(2, NodeType.TABLE, table.to_json()))])
    assert text.splitlines()[2] == "| one<br># two \\| x | 2 |"
    assert _render([TreeNode(_node(2, NodeType.TABLE, table.to_json()))]).count("<tr>") == 2


def test_a_table_without_header_gets_an_empty_one() -> None:
    table = Table((("x", "y"),), header=False)
    html = _render([TreeNode(_node(2, NodeType.TABLE, table.to_json()))])
    assert "<td>x</td>" in html and "<th></th>" in html


def test_a_table_inside_a_block_follows_its_bullets() -> None:
    block = TreeNode(
        _node(1, NodeType.BLOCK, "Results"),
        [
            TreeNode(_node(2, NodeType.LINE, "one", parent_id=1)),
            TreeNode(_node(3, NodeType.TABLE, GRID.to_json(), parent_id=1, position=1)),
        ],
    )
    html = _render([block])
    assert "<li>one</li>" in html and "<td>Pepsin</td>" in html


# Storage: migration 10, saving, search, restart


def test_upgrade_to_tables_keeps_every_node_and_its_index() -> None:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, MIGRATIONS[:9])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('A');"
        "INSERT INTO notes(notebook_id, title) VALUES (1, 'N');"
        "INSERT INTO nodes(note_id, position, type, content) VALUES (1, 0, 'chapter', 'Cache');"
        "INSERT INTO nodes(note_id, parent_id, position, type, content, marks)"
        " VALUES (1, 1, 0, 'line', 'Lines', '[[0, 5, \"bold\"]]');"
    )
    before = conn.execute("SELECT * FROM nodes ORDER BY id").fetchall()
    assert migrate(conn) == len(MIGRATIONS) - 9  # tables (6.13), then later ones
    after = conn.execute("SELECT * FROM nodes ORDER BY id").fetchall()
    assert after == [(*row, None) for row in before]  # task 8.10 added ``graph``
    hits = conn.execute("SELECT rowid FROM nodes_fts WHERE nodes_fts MATCH 'lines'").fetchall()
    assert hits == [(2,)]
    # The parent reference still cascades, and to the renamed table.
    conn.execute("DELETE FROM nodes WHERE id = 1")
    assert conn.execute("SELECT COUNT(*) FROM nodes").fetchone() == (0,)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


def _note(repo: Repository) -> int:
    notebook = repo.create_notebook("Biology")
    return repo.create_note(notebook.id, "Digestion").id


def test_the_index_holds_cell_text_and_follows_edits(repo: Repository) -> None:
    note_id = _note(repo)
    node = repo.add_node(note_id, NodeType.TABLE, GRID.to_json())
    assert [n.id for n in repo.search("pepsin")] == [node.id]
    assert repo.search("rows") == [] and repo.search("header") == []
    repo.update_node(node.id, content=GRID.with_cell(1, 0, "Trypsin").to_json())
    assert repo.search("pepsin") == []
    assert [n.id for n in repo.search("trypsin")] == [node.id]
    repo.delete_node(node.id)
    assert repo.search("trypsin") == []
    assert repo._conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]


def test_the_database_refuses_a_child_under_a_table_or_bad_json(repo: Repository) -> None:
    note_id = _note(repo)
    table = repo.add_node(note_id, NodeType.TABLE, GRID.to_json())
    line = repo.add_node(note_id, NodeType.LINE, "x")
    with pytest.raises(sqlite3.IntegrityError):
        repo.add_node(note_id, NodeType.LINE, "child", parent_id=table.id)
    with pytest.raises(sqlite3.IntegrityError):
        repo.update_node(line.id, parent_id=table.id)
    with pytest.raises(sqlite3.IntegrityError):
        repo.add_node(note_id, NodeType.TABLE, "not json")


def test_a_saved_table_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "notes.db"
    conn = connect(path)
    repo = Repository(conn)
    note_id = _note(repo)
    first = repo.add_node(note_id, NodeType.LINE, "start")
    session = EditSession(Tree.from_forest(repo.load_tree(note_id)), title="D", note_id=note_id)
    new_id = session.new_id()
    session.push(toolbar.new_node(session.tree, first.id, new_id, NodeType.TABLE))
    edited = Table.from_json(session.tree[new_id].content).with_cell(0, 0, "Enzyme")
    session.push(SetContent(new_id, edited.to_json()))
    repo.save_tree(note_id, session.tree)
    conn.close()
    repo = Repository(connect(path))
    tables = [
        i.node for t in repo.load_tree(note_id) for i in t.walk() if i.node.type is NodeType.TABLE
    ]
    assert len(tables) == 1 and Table.from_json(tables[0].content) == edited
    assert [n.id for n in repo.search("enzyme")] == [tables[0].id]


def test_a_table_survives_backup_and_restore(tmp_path: Path) -> None:
    library = tmp_path / "lib"
    library.mkdir()
    conn = connect(library / DATABASE)
    repo = Repository(conn)
    note_id = _note(repo)
    repo.add_node(note_id, NodeType.TABLE, GRID.to_json())
    conn.close()
    made = create_backup(library, tmp_path / "b.zip")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    connect(fresh / DATABASE).close()
    stage_restore(made, fresh)
    result = apply_pending_restore(fresh)
    assert result is not None and result.restored is not None
    repo = Repository(connect(fresh / DATABASE))
    found = repo.search("amylase")
    assert len(found) == 1 and Table.from_json(found[0].content) == GRID
