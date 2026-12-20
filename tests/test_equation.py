"""Typed equations (task 7.24) without Qt: drawing, unreadable LaTeX, the tree rules,
undo, search, Markdown, copy and paste, drafts, versions and the migration."""

from __future__ import annotations

import sqlite3
import time

import pytest

from markdown_check import Block, rendered_outline
from notes_helper.core import clipboard, toolbar
from notes_helper.core import tree as ops
from notes_helper.core.equation import (
    MAX_COST,
    TOO_DEEP,
    find_in_source,
    layout_cost,
    markdown_lines,
    problem,
    render,
    symbol_text,
    to_mathml,
    typed_equation,
)
from notes_helper.core.history import EditSession
from notes_helper.core.markdown import to_markdown
from notes_helper.core.marks import Format, Mark
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.search import find_in_text, find_matches
from notes_helper.core.study import equation_blanks, note_blanks
from notes_helper.core.tree import TableChildError, Tree, TreeError
from notes_helper.db import Repository, connect, migrate
from notes_helper.db.migrations import MIGRATIONS
from test_markdown import check_renders, n

NOTE = 1
FRACTION = r"\frac{a}{b}"
COLOUR = "#e6e6e6"


def _cfrac(levels: int) -> str:
    """The golden ratio's continued fraction, ``levels`` deep."""
    source = "1"
    for _ in range(levels):
        source = rf"1+\cfrac{{1}}{{{source}}}"
    return source


def _node(
    node_id: int,
    type: NodeType = NodeType.LINE,
    content: str = "",
    parent_id: int | None = None,
    position: int = 0,
    *,
    page: int | None = None,
    image_path: str | None = None,
) -> Node:
    return Node(
        id=node_id,
        note_id=NOTE,
        parent_id=parent_id,
        position=position,
        type=type,
        content=content,
        style=Style(),
        source_page=page,
        image_path=image_path,
    )


def _tree() -> Tree:
    """A heading, an equation, a line, and an imported equation picture."""
    return Tree(
        [
            _node(1, NodeType.HEADING, "Ratios"),
            _node(2, NodeType.EQUATION, FRACTION, position=1),
            _node(3, NodeType.LINE, "after", position=2),
            _node(4, NodeType.IMAGE, "x = a over b", position=3, page=2, image_path="eq.png"),
        ]
    )


# Drawing


@pytest.mark.parametrize(
    "source",
    [
        FRACTION,
        r"\int_0^1 x^2\,dx",
        r"\begin{pmatrix} a & b \\ c & d \end{pmatrix}",
        r"f(x) = \begin{cases} 0 & x < 0 \\ 1 & x \ge 0 \end{cases}",
        r"A \xrightarrow{\Delta} B",
        r"\begin{aligned} a &= b \\ c &= d \end{aligned}",
        r"\sum_{i=1}^{n} i = \binom{n+1}{2}",
    ],
)
def test_equations_draw_as_svg_in_the_colour_asked(source: str) -> None:
    drawn = render(source, 20.0, COLOUR)
    assert drawn.ok, drawn.problem
    assert drawn.svg.startswith("<svg")
    assert COLOUR in drawn.svg
    assert "<symbol" not in drawn.svg  # SVG 1.1: Qt draws no glyph of SVG 2's


def test_the_same_equation_is_drawn_once() -> None:
    render.cache_clear()
    first = render(FRACTION, 18.0, COLOUR)
    assert render(FRACTION, 18.0, COLOUR) is first
    assert render.cache_info().hits == 1


@pytest.mark.parametrize(
    ("source", "says"),
    [
        (r"\frac{a}{", "never closed"),
        (r"a}", "no {"),
        (r"\foo + 1", r"Unknown command \foo"),
        (r"\begin{wrong} a \end{wrong}", "Unknown environment {wrong}"),
        (r"\begin{matrix} a", r"\end"),
        (r"a & b", "environment"),
        (r"\frac", "missing at the end"),
        (r"x^", "missing after ^"),
        ("   ", "Type an equation"),
    ],
)
def test_unreadable_latex_says_what_is_wrong(source: str, says: str) -> None:
    found = problem(source)
    assert says.lower() in found.lower(), found
    drawn = render(source, 20.0, COLOUR)
    assert not drawn.ok and drawn.problem == found


def test_a_deep_continued_fraction_is_refused_quickly() -> None:
    """The golden ratio's fraction: past the cap it is refused, never drawn for minutes."""
    start = time.perf_counter()
    for levels in (8, 20, 200):
        assert problem(_cfrac(levels)) == TOO_DEEP
    assert time.perf_counter() - start < 2.0
    assert problem(_cfrac(5)) == ""  # a few levels still draw


def test_layout_cost_doubles_with_each_level() -> None:
    import xml.etree.ElementTree as ET

    costs = [layout_cost(ET.fromstring(to_mathml(_cfrac(k))[0])) for k in (3, 4, 5)]
    assert costs[0] < costs[1] < costs[2] < MAX_COST
    assert costs[2] / costs[1] > 1.8


# Search


def test_an_equation_is_found_by_its_source_and_its_symbols() -> None:
    source = r"\sigma^2 = \frac{1}{n}"
    assert find_in_source(source, "frac", find_in_text) == [(12, 4)]
    assert find_in_source(source, "\u03c3", find_in_text) == [(0, 6)]  # covers \sigma
    assert find_in_source(source, "\u03c3^2", find_in_text) == [(0, 8)]
    assert find_in_source(source, "pi", find_in_text) == []
    assert symbol_text(r"\alpha+\beta")[0] == "\u03b1+\u03b2"


def test_find_matches_reaches_equation_rows() -> None:
    forest = _tree().to_forest()
    matches = find_matches(forest, "frac")
    assert [(m.node_id, m.start, m.length) for m in matches] == [(2, 1, 4)]


# Typing $$...$$


@pytest.mark.parametrize(
    ("typed", "source"),
    [
        ("$$x^2$$", "x^2"),
        ("  $$ \\frac{a}{b} $$ ", r"\frac{a}{b}"),
        ("$$$$", None),
        ("$$a$$ and $$b$$", None),
        ("costs $$5$$", None),
        ("$x$", None),
    ],
)
def test_a_whole_row_of_dollars_is_an_equation(typed: str, source: str | None) -> None:
    assert typed_equation(typed) == source


# The tree


def test_nothing_goes_under_an_equation() -> None:
    tree = _tree()
    with pytest.raises(TableChildError):
        ops.insert(tree, _node(9), parent_id=2)
    with pytest.raises(TableChildError):
        ops.move(tree, 3, 2)
    with pytest.raises(TableChildError):
        ops.indent(tree, 3)  # its previous sibling is the equation
    with pytest.raises(TreeError):
        ops.split(tree, 2, 1, 9)
    with pytest.raises(TreeError):
        ops.merge(tree, 3, 2)
    with pytest.raises(TreeError):
        ops.change_type(tree, 2, NodeType.LINE)
    with pytest.raises(TreeError):
        ops.change_type(tree, 3, NodeType.EQUATION)


def test_an_equation_is_highlighted_as_a_whole() -> None:
    tree = ops.set_marks(_tree(), 2, (Mark(2, 4, Format.HIGHLIGHT_GREEN), Mark(0, 3, Format.BOLD)))
    assert tree[2].marks == (Mark(0, len(FRACTION), Format.HIGHLIGHT_GREEN),)
    tree = ops.set_content(tree, 2, r"\sqrt{2}")
    assert tree[2].marks == (Mark(0, 8, Format.HIGHLIGHT_GREEN),)
    assert toolbar.set_highlight(tree, [2], None) != []


def test_insert_edit_and_picture_are_one_undo_step_each() -> None:
    session = EditSession(_tree(), title="Ratios", note_id=NOTE)
    new_id = session.new_id()
    session.push(toolbar.new_equation(session.tree, 3, new_id, r"\pi"))
    assert session.tree[new_id].type is NodeType.EQUATION
    assert session.tree[new_id].position == session.tree[3].position + 1
    session.push_all("Edit equation", toolbar.edit_equation(session.tree, new_id, r"\pi r^2"))
    session.push_all(
        "Type equation", toolbar.make_equation(session.tree, 4, r"x = \frac{a}{b}", "Type equation")
    )
    picture = session.tree[4]
    assert picture.type is NodeType.EQUATION and picture.image_path is None
    session.history.undo()
    assert session.tree[4].type is NodeType.IMAGE and session.tree[4].image_path == "eq.png"
    session.history.undo()
    assert session.tree[new_id].content == r"\pi"
    session.history.undo()
    assert new_id not in session.tree


def test_only_imported_captioned_pictures_count_as_equation_pictures() -> None:
    tree = Tree(
        [
            *_tree().walk(),
            _node(5, NodeType.IMAGE, "", position=4, page=2, image_path="a.png"),
            _node(6, NodeType.IMAGE, "mine", position=5, image_path="b.png"),
        ]
    )
    assert toolbar.is_equation_picture(tree, 4)
    assert not toolbar.is_equation_picture(tree, 5)  # no caption
    assert not toolbar.is_equation_picture(tree, 6)  # the student's own
    assert not toolbar.is_equation_picture(tree, 2)


def test_study_hides_a_highlighted_equation_whole_and_never_counts_it() -> None:
    hidden = (
        Mark(0, len(FRACTION), Format.HIGHLIGHT_YELLOW),
        Mark(0, len(FRACTION), Format.HIDDEN),
    )
    tree = ops.set_marks(_tree(), 2, hidden)
    forest = tree.to_forest()
    assert equation_blanks(forest) == [(2, 0)]
    assert all(key[0] != 2 for key in note_blanks(forest))


# Markdown


def test_markdown_writes_the_source_between_double_dollars() -> None:
    source = "a &= b \\\\\n\n  c &= d"
    assert markdown_lines(source) == ["$$", "a &= b \\\\", "  c &= d", "$$"]
    forest = [
        n("heading", "Ratios", n("equation", FRACTION), n("line", "after")),
        n("block", "Rules", n("equation", r"x_1 * y_2 * z")),
        n("equation", "   "),  # nothing typed: nothing written
    ]
    text = check_renders(forest)
    assert "$$\n\\frac{a}{b}\n$$" in text
    assert "- $$\n  x_1 * y_2 * z\n  $$" in text
    outline = rendered_outline(text)
    assert Block("equation", FRACTION) in outline
    assert Block("item-equation", r"x_1 * y_2 * z") in outline


def test_a_multi_line_equation_round_trips() -> None:
    source = "\\begin{aligned}\n  a &= b \\\\\n  c &= d\n\\end{aligned}"
    text = to_markdown([n("equation", source)])
    (block,) = rendered_outline(text)
    assert block.kind == "equation"
    assert block.text == "\n".join(markdown_lines(source)[1:-1])  # indents kept


# Copy and paste


def test_copy_and_paste_keep_an_equation() -> None:
    tree = _tree()
    copied = clipboard.copy_rows(tree, [2], lambda _: None)
    assert copied is not None
    assert clipboard.plain_text(copied) == FRACTION + "\n"  # other apps get the source
    back = clipboard.from_json(clipboard.to_json(copied))
    assert back is not None
    ids = iter(range(100, 200))
    (node,) = clipboard.paste_nodes(
        back, note_id=NOTE, new_id=lambda: next(ids), picture=lambda _: None
    )
    assert node.type is NodeType.EQUATION and node.content == FRACTION
    pasted = ops.insert_tree(tree, [node], parent_id=None, index=3)
    assert pasted[100].content == FRACTION


# Storage


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


def _note(repo: Repository) -> int:
    notebook = repo.create_notebook("Maths")
    return repo.create_note(notebook.id, "Ratios").id


def test_the_database_keeps_an_equation_and_indexes_its_source(repo: Repository) -> None:
    note_id = _note(repo)
    node = repo.add_node(note_id, NodeType.EQUATION, r"\phi = \frac{1+\sqrt{5}}{2}")
    assert repo.load_tree(note_id)[0].node.type is NodeType.EQUATION
    assert [n.id for n in repo.search("frac")] == [node.id]
    assert [n.id for n in repo.search("sqrt")] == [node.id]
    with pytest.raises(sqlite3.IntegrityError):
        repo.add_node(note_id, NodeType.LINE, "child", parent_id=node.id)
    line = repo.add_node(note_id, NodeType.LINE, "x")
    with pytest.raises(sqlite3.IntegrityError):
        repo.update_node(line.id, parent_id=node.id)


def test_drafts_and_versions_keep_equations(repo: Repository) -> None:
    note_id = _note(repo)
    first = repo.add_node(note_id, NodeType.LINE, "start")
    session = EditSession(
        Tree.from_forest(repo.load_tree(note_id)), title="Ratios", note_id=note_id
    )
    new_id = session.new_id()
    session.push(toolbar.new_equation(session.tree, first.id, new_id, _cfrac(30)))
    repo.save_draft(note_id, "Ratios", session.tree)
    draft = repo.load_draft(note_id)
    assert draft is not None
    kept = [node for node in draft.nodes if node.type is NodeType.EQUATION]
    assert [node.content for node in kept] == [_cfrac(30)]  # too deep to draw: kept as typed
    repo.save_tree(note_id, session.tree)
    version = repo.add_version(note_id)
    stored = repo.version_tree(version.id)
    assert [n.content for n in stored.walk() if n.type is NodeType.EQUATION] == [_cfrac(30)]


def test_the_migration_keeps_every_row_and_allows_equations() -> None:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, MIGRATIONS[:11])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('A');"
        "INSERT INTO notes(notebook_id, title) VALUES (1, 'N');"
        "INSERT INTO nodes(note_id, position, type, content) VALUES (1, 0, 'chapter', 'Ratios');"
        "INSERT INTO nodes(note_id, parent_id, position, type, content)"
        " VALUES (1, 1, 0, 'line', 'Lines');"
    )
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO nodes(note_id, position, type, content) VALUES (1, 1, 'equation', 'x')"
        )
    before = conn.execute("SELECT * FROM nodes ORDER BY id").fetchall()
    assert migrate(conn, MIGRATIONS[:12]) == 1
    assert conn.execute("SELECT * FROM nodes ORDER BY id").fetchall() == before
    conn.execute(
        "INSERT INTO nodes(note_id, position, type, content) VALUES (1, 1, 'equation', '\\frac')"
    )
    hits = conn.execute("SELECT rowid FROM nodes_fts WHERE nodes_fts MATCH 'frac'").fetchall()
    assert hits == [(3,)]
    with pytest.raises(sqlite3.IntegrityError):  # childless, by trigger
        conn.execute(
            "INSERT INTO nodes(note_id, parent_id, position, type, content)"
            " VALUES (1, 3, 0, 'line', 'x')"
        )
    conn.execute("DELETE FROM nodes WHERE id = 1")  # the parent still cascades
    assert conn.execute("SELECT COUNT(*) FROM nodes").fetchone() == (1,)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
