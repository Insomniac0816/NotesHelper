"""Inline formatting (task 6.4) without Qt: the marks, the tree operations and undo steps
that carry them, storage (Save, restart, drafts, versions, backup), search and Markdown
export."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from markdown_it import MarkdownIt

from notes_helper.core import marks as fm
from notes_helper.core import toolbar
from notes_helper.core.history import EditSession, History, SetContent, SetMarks
from notes_helper.core.markdown import formatted_lines, render, to_markdown
from notes_helper.core.marks import Format, Mark
from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.tree import Tree, change_type, merge, set_content, set_marks, split
from notes_helper.db import Repository, connect
from notes_helper.db.backup import DATABASE, apply_pending_restore, create_backup, stage_restore
from notes_helper.db.migrations import MIGRATIONS, migrate

B, IT, C, M = Format.BOLD, Format.ITALIC, Format.CODE, Format.MATH


def _node(
    node_id: int,
    content: str,
    marks: fm.Marks = (),
    *,
    parent_id: int | None = None,
    position: int = 0,
    type: NodeType = NodeType.LINE,
) -> Node:
    return Node(node_id, 1, parent_id, position, type, content, Style(), None, None, marks)


# The marks


def test_normalise_merges_clamps_sorts_and_drops_empty_spans() -> None:
    marks = [Mark(4, 9, B), Mark(0, 3, B), Mark(3, 4, B), Mark(2, 2, IT), Mark(-2, 1, IT)]
    assert fm.normalise(marks, 6) == (Mark(0, 1, IT), Mark(0, 6, B))


def test_code_and_formula_never_share_a_character() -> None:
    assert fm.normalise([Mark(0, 4, C), Mark(2, 6, M)], 6) == (Mark(0, 2, C), Mark(2, 6, M))
    code = (Mark(0, 6, C),)
    assert fm.toggle(code, 6, 2, 4, M) == (Mark(0, 2, C), Mark(2, 4, M), Mark(4, 6, C))


def test_toggle_adds_unless_the_whole_range_has_it() -> None:
    half = fm.toggle((), 10, 0, 5, B)
    assert half == (Mark(0, 5, B),)
    assert fm.toggle(half, 10, 0, 10, B) == (Mark(0, 10, B),)  # partly bold: all bold
    assert fm.toggle(half, 10, 1, 3, B) == (Mark(0, 1, B), Mark(3, 5, B))  # all bold: off
    assert fm.toggle(half, 10, 3, 3, IT) == half  # nothing selected: no change


def test_cut_and_join_are_split_and_merge() -> None:
    marks = (Mark(0, 4, B), Mark(2, 8, IT))
    assert fm.cut(marks, 0, 3) == (Mark(0, 3, B), Mark(2, 3, IT))
    assert fm.cut(marks, 3, 8) == (Mark(0, 1, B), Mark(0, 5, IT))
    rejoined = fm.join(fm.cut(marks, 0, 3), 3, fm.cut(marks, 3, 8), 5)
    assert rejoined == marks


def test_adjust_moves_marks_with_an_edit() -> None:
    bold = (Mark(4, 8, B),)  # "the BOLD word"
    assert fm.adjust(bold, "the bold word", "see the bold word") == (Mark(8, 12, B),)
    assert fm.adjust(bold, "the bold word", "the bo-ld word") == (Mark(4, 9, B),)  # inside
    assert fm.adjust(bold, "the bold word", "the boldest word") == (Mark(4, 8, B),)  # after
    assert fm.adjust(bold, "the bold word", "the old word") == (Mark(4, 7, B),)
    assert fm.adjust(bold, "the bold word", "the word") == ()


def test_marks_round_trip_through_json() -> None:
    marks = (Mark(0, 3, B), Mark(5, 9, M))
    assert fm.to_json(marks) == '[[0,3,"bold"],[5,9,"math"]]'
    assert fm.from_json(fm.to_json(marks)) == marks
    assert fm.from_json("") == fm.from_json("[]") == ()
    with pytest.raises(ValueError):
        fm.from_json('[[0, 3, "underline"]]')
    with pytest.raises(ValueError):
        fm.from_json('{"bold": [0, 3]}')


# Tree operations


def test_split_and_merge_keep_the_formatting_with_its_text() -> None:
    tree = Tree([_node(1, "one TWO three", (Mark(0, 13, IT), Mark(4, 7, B)))])
    cut = split(tree, 1, 5, 2)
    assert cut[1].marks == (Mark(0, 5, IT), Mark(4, 5, B))
    assert cut[2].content == "WO three"
    assert cut[2].marks == (Mark(0, 2, B), Mark(0, 8, IT))
    assert merge(cut, 2, 1)[1] == tree[1]


def test_set_content_takes_marks_or_moves_the_old_ones() -> None:
    tree = Tree([_node(1, "a bold word", (Mark(2, 6, B),))])
    assert set_content(tree, 1, "a bold wordy")[1].marks == (Mark(2, 6, B),)
    assert set_content(tree, 1, "x a bold word")[1].marks == (Mark(4, 8, B),)
    assert set_content(tree, 1, "a bold word", (Mark(0, 1, IT),))[1].marks == (Mark(0, 1, IT),)


def test_captions_stay_plain_text() -> None:
    picture = _node(1, "caption", type=NodeType.IMAGE)
    tree = Tree([picture])
    assert set_marks(tree, 1, (Mark(0, 3, B),)) is tree
    assert set_content(tree, 1, "new", (Mark(0, 3, B),))[1].marks == ()
    line = Tree([_node(1, "bold", (Mark(0, 4, B),))])
    assert change_type(line, 1, NodeType.IMAGE)[1].marks == ()
    assert change_type(line, 1, NodeType.HEADING)[1].marks == (Mark(0, 4, B),)


# Undo


def test_a_format_change_is_one_undo_step_between_typing() -> None:
    clock = iter(float(n) for n in range(100))
    history = History(Tree([_node(1, "")]), clock=lambda: next(clock))
    for text in ("w", "wo", "wor", "word"):
        history.push(SetContent(1, text, marks=()))
    history.push(SetMarks(1, (Mark(0, 4, B),), label="Bold"))
    history.push(SetContent(1, "words", marks=(Mark(0, 5, B),)))
    assert history.undo_label == "Typing"
    history.undo()
    assert history.tree[1].marks == (Mark(0, 4, B),)
    assert history.undo_label == "Bold"
    history.undo()
    assert history.tree[1].content == "word"
    assert not history.tree[1].marks
    history.undo()
    assert history.tree[1].content == ""  # the word typed was one step


def test_format_on_selected_rows_toggles_their_whole_text_as_one_step() -> None:
    tree = Tree(
        [
            _node(1, "first", (Mark(0, 5, B),)),
            _node(2, "second", position=1),
            _node(3, "", position=2),
            _node(4, "picture", position=3, type=NodeType.IMAGE),
        ]
    )
    session = EditSession(tree)
    session.push_all("Bold", toolbar.set_format(tree, [1, 2, 3, 4], B))
    after = session.tree
    assert [after[i].marks for i in (1, 2, 3, 4)] == [(Mark(0, 5, B),), (Mark(0, 6, B),), (), ()]
    session.push_all("Bold", toolbar.set_format(after, [1, 2], B))  # all bold: off
    assert session.tree[1].marks == session.tree[2].marks == ()
    session.history.undo()
    assert session.tree == after
    assert session.summary().edited == {2}  # formatting counts as a change


# Storage


def _note_with_marks(repo: Repository) -> tuple[int, Tree]:
    book = repo.create_notebook("Physics")
    note = repo.create_note(book.id, "Waves")
    repo.add_node(note.id, NodeType.LINE, "plain text")
    tree = Tree(item.node for root in repo.load_tree(note.id) for item in root.walk())
    (node_id,) = (n.id for n in tree.walk())
    marks = (Mark(0, 5, B), Mark(6, 10, M))
    return note.id, set_marks(tree, node_id, marks)


def test_formatting_survives_save_and_restart(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    repo = Repository(connect(path))
    note_id, tree = _note_with_marks(repo)
    repo.save_tree(note_id, tree)
    reopened = Repository(connect(path))
    (root,) = reopened.load_tree(note_id)
    assert root.node.marks == (Mark(0, 5, B), Mark(6, 10, M))


def test_formatting_survives_drafts_and_version_restore(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note_id, tree = _note_with_marks(repo)
    repo.save_draft(note_id, "Waves", tree)
    draft = repo.load_draft(note_id)
    assert draft is not None and draft.nodes[0].marks == (Mark(0, 5, B), Mark(6, 10, M))

    repo.save_tree(note_id, tree)
    saved = repo.list_versions(note_id)[0]
    (node_id,) = (n.id for n in tree.walk())
    repo.save_tree(note_id, set_marks(tree, node_id, ()))
    assert repo.load_tree(note_id)[0].node.marks == ()
    repo.restore_version(saved.id)
    assert repo.load_tree(note_id)[0].node.marks == (Mark(0, 5, B), Mark(6, 10, M))


def test_drafts_and_versions_from_before_marks_still_load(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note_id, tree = _note_with_marks(repo)
    repo.save_tree(note_id, tree)
    conn = sqlite3.connect(tmp_path / "library.db")
    conn.execute("UPDATE note_versions SET data = json_remove(data, '$.nodes[0].marks')")
    conn.commit()
    conn.close()
    (version,) = repo.list_versions(note_id)
    assert next(repo.version_tree(version.id).walk()).marks == ()


def test_formatting_survives_backup_and_restore(tmp_path: Path) -> None:
    library = tmp_path / "library"
    library.mkdir()
    conn = connect(library / DATABASE)
    try:
        repo = Repository(conn)
        note_id, tree = _note_with_marks(repo)
        repo.save_tree(note_id, tree)
        made = create_backup(library, tmp_path / "b.zip")
        (node_id,) = (n.id for n in tree.walk())
        repo.update_node(node_id, marks=())
    finally:
        conn.close()
    stage_restore(made, library)
    result = apply_pending_restore(library)
    assert result is not None and result.restored is not None
    conn = connect(library / DATABASE)
    try:
        marks = Repository(conn).load_tree(note_id)[0].node.marks
    finally:
        conn.close()
    assert marks == (Mark(0, 5, B), Mark(6, 10, M))


def test_migration_gives_existing_nodes_no_marks() -> None:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    migrate(conn, MIGRATIONS[:8])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('A');"
        "INSERT INTO notes(notebook_id, title) VALUES (1, 'N');"
        "INSERT INTO nodes(note_id, position, type, content) VALUES (1, 0, 'line', 'cache');"
    )
    assert migrate(conn, MIGRATIONS[:9]) == 1
    assert conn.execute("SELECT content, marks FROM nodes").fetchone() == ("cache", "[]")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE nodes SET marks = 'not json'")


# Search


def test_search_finds_formatted_words_and_never_the_markup(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note_id, tree = _note_with_marks(repo)
    repo.save_tree(note_id, tree)
    assert [n.content for n in repo.search("plain")] == ["plain text"]
    assert [n.content for n in repo.search("text", note_id)] == ["plain text"]
    for markup in ("bold", "math", "[[0"):
        assert repo.search(markup) == []


# Markdown export


def _inline(markdown: str) -> str:
    return str(MarkdownIt("commonmark").renderInline(markdown))


def _export(content: str, marks: fm.Marks, type: NodeType = NodeType.LINE) -> str:
    return to_markdown([TreeNode(_node(1, content, marks, type=type))])


def test_markdown_writes_the_four_styles() -> None:
    marks = (Mark(0, 4, B), Mark(5, 11, IT), Mark(12, 16, C), Mark(17, 22, M))
    text = _export("bold italic code x^2+y", marks)
    assert text == "- **bold** *italic* `code` $x^2+y$\n"


def test_markdown_still_escapes_plain_text_around_formatting() -> None:
    text = _export("1. a*b and *c*", (Mark(3, 6, B),))
    assert text == "- 1\\. **a\\*b** and \\*c\\*\n"
    assert _inline(text.removeprefix("- ").strip()) == "1. <strong>a*b</strong> and *c*"


@pytest.mark.parametrize(
    ("content", "marks", "html"),
    [
        (
            "ab cd ef",
            (Mark(0, 5, B), Mark(3, 8, IT)),
            "<strong>ab <em>cd</em></strong> <em>ef</em>",
        ),
        ("ab cd", (Mark(0, 5, IT), Mark(0, 2, B)), "<em><strong>ab</strong> cd</em>"),
        ("a b", (Mark(0, 2, B),), "<strong>a</strong> b"),  # the space goes outside
        ("use a`b", (Mark(4, 7, C),), "use <code>a`b</code>"),
        ("x  * y", (Mark(0, 1, M),), "$x$ * y"),
        ("two\nlines", (Mark(2, 6, B),), "tw<strong>o</strong>"),
    ],
)
def test_markdown_formatting_renders_as_intended(content: str, marks: fm.Marks, html: str) -> None:
    first = formatted_lines(content, marks)[0]
    assert _inline(render(first)) == html


def test_backticks_in_two_formulas_do_not_make_code_of_the_text_between() -> None:
    """Some LaTeX PDFs hold the letter ell as a backtick (found in task 9.4)."""
    text = "lines `a where a is any number, on `a?"
    marks = (fm.Mark(6, 8, M), fm.Mark(15, 16, M), fm.Mark(35, 37, M))
    markdown = render(formatted_lines(text, marks)[0])
    assert markdown == "lines \\`a where $a$ is any number, on \\`a?"
    assert "<code>" not in _inline(markdown)


def test_markdown_formatting_in_titles_and_headings() -> None:
    title = _export("Key idea here", (Mark(0, 3, B), Mark(4, 8, IT)), NodeType.BLOCK)
    assert title == "**Key *idea* here**\n"  # bold adds nothing to a bold title
    assert _inline(title.strip()) == "<strong>Key <em>idea</em> here</strong>"
    heading = _export("Fourier f(x)", (Mark(8, 12, M),), NodeType.CHAPTER)
    assert heading == "# Fourier $f(x)$\n"


def test_markdown_leaves_captions_plain() -> None:
    text = _export("a *caption*", (), NodeType.IMAGE)
    assert "\\*caption\\*" in text


def test_runs_of_text_without_marks() -> None:
    # Task 7.21: the common case skips the work per character, with the same result.
    assert fm.runs("", ()) == []
    assert fm.runs("plain text", ()) == [("plain text", fm.PLAIN)]
    bold = Mark(0, 5, Format.BOLD)
    assert fm.runs("plain text", iter([bold])) == [
        ("plain", frozenset({Format.BOLD})),
        (" text", fm.PLAIN),
    ]
