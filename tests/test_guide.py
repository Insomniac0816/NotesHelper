"""The help's content (core/guide.py) and the Getting started notebook in storage
(db/guide.py), task 5.3.

Checks: the editing guide names only real shortcuts and says how to do each row; the
Getting started notebook covers every topic of the task, its editing chapter covers the
editing guide, keys are filled in from the functions given; it is stored as real nodes in
a normal notebook with no PDF, in one transaction.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from notes_helper.core.blank_note import is_new_note
from notes_helper.core.guide import (
    EDITING_GUIDE,
    EDITING_TITLE,
    GUIDE_NOTEBOOK_NAME,
    LATEX_TITLE,
    GuideNode,
    count_nodes,
    editing_nodes,
    guide_notes,
    guide_shortcuts,
    row_how,
)
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.table import Table
from notes_helper.db import Repository, connect
from notes_helper.db.guide import create_guide_notebook
from notes_helper.ui.help.guide_notebook import PICTURES_DIR, keys_text
from notes_helper.ui.shortcuts import SHORTCUTS


def _keys(name: str) -> str:
    return f"<{name}>"


def _caps(action: str) -> str:
    return f"[{action}]"


def _texts(nodes: tuple[GuideNode, ...] | list[GuideNode]) -> list[str]:
    return [t for node in nodes for t in (node.content, *_texts(node.children))]


def _shown(nodes: tuple[GuideNode, ...] | list[GuideNode]) -> list[str]:
    """What the student reads: a table's cells, not the JSON that holds them."""
    shown = []
    for node in nodes:
        if node.type is NodeType.TABLE:
            shown += [cell for row in Table.from_json(node.content).rows for cell in row]
        else:
            shown.append(node.content)
        shown += _shown(node.children)
    return shown


def test_the_guide_shows_only_shortcuts_of_the_table() -> None:
    names = {s.name for s in SHORTCUTS}
    assert guide_shortcuts() <= names
    # The typing keys the task lists are all in the table, so the guide can show them.
    assert {"split_row", "line_break", "join_rows", "paste_lines", "paste_rows"} <= (
        guide_shortcuts()
    )


def test_the_guide_has_the_groups_of_the_task() -> None:
    assert [g.title for g in EDITING_GUIDE] == [
        "Typing",
        "Selecting",
        "Structure",
        "Formatting",  # task 6.15: the v1.1 formatting, highlight and insert keys
        "Saving",
    ]
    selecting = next(g for g in EDITING_GUIDE if g.title == "Selecting")
    assert {r.mouse for r in selecting.rows} >= {"Click", "Shift+Click", "Ctrl+Click"}
    structure = " ".join(r.text for g in EDITING_GUIDE for r in g.rows if g.title == "Structure")
    for words in ("Indent", "Outdent", "up", "down", "put them under", "handle", "Remove line",
                  "Drop block"):  # fmt: skip
        assert words in structure


def test_the_guide_says_dragging_sideways_changes_the_level() -> None:
    """Task 6.7 (was 4.5's drop on the middle of a row): moving sideways while dragging
    picks the level, and further right puts the rows under the row above."""
    rows = [r for g in EDITING_GUIDE for r in g.rows if r.mouse == "Drag"]
    assert any("sideways" in r.text and "under the row above" in r.text for r in rows)
    assert not any("ring" in r.text for r in rows)
    move_under = next(n for n in guide_notes(_keys, _caps) if n.title == "Move under")
    assert any("sideways" in t for t in _texts(move_under.nodes))


def test_every_row_says_how_but_leaving() -> None:
    for group in EDITING_GUIDE:
        for row in group.rows:
            how = row_how(row, _keys, _caps)
            assert bool(how) is (row.label != "Leaving"), row.text


def test_row_how_joins_keys_mouse_and_button() -> None:
    move_under = next(r for g in EDITING_GUIDE for r in g.rows if r.shortcuts == ("move_under",))
    assert row_how(move_under, _keys, _caps) == "<move_under>, or the Move under… button"
    shift_click = next(r for g in EDITING_GUIDE for r in g.rows if r.mouse == "Shift+Click")
    assert row_how(shift_click, _keys, _caps) == "[Shift+Click]"


def test_the_guide_never_names_the_same_keys_twice() -> None:
    """Enter and the number pad's Enter are two keys with one name (Follow the link)."""
    for item in SHORTCUTS:
        forms = keys_text(item.name).split(" / ")
        assert len(forms) == len(set(forms)), item.name
    assert keys_text("row_moves", mac=False) == "↑ / ↓"  # two keys, both shown


def test_the_notebook_covers_every_topic() -> None:
    titles = [n.title for n in guide_notes(_keys, _caps)]
    assert titles == [
        "Welcome",
        "Import a lecture",  # PowerPoint and Word too, task 8.18
        "Review and restore",
        "Write a blank note",
        "Organise your notebooks",  # task 8.18
        "Read and search",
        "Focus mode and outline",
        EDITING_TITLE,
        "Remove line vs Drop block",
        "Move under",
        "Formatting and tables",
        "Links between notes",  # task 9.18, and the one after it
        "Charts and diagrams",
        "Maths and equations",  # task 7.14
        LATEX_TITLE,  # task 7.14
        "Study mode",
        "Workshop",  # task 8.18, and the three after it
        "Flashcards",
        "Concept maps",
        "Graph sketcher",
        "Original PDF",
        "Version history",
        "Export and backup",
        "Look and feel",  # task 7.14
        "Themes",  # task 7.19
        "Notemate",  # task 8.18
    ]
    for note in guide_notes(_keys, _caps):
        assert note.nodes, note.title  # never an empty (new) note


def test_the_editing_chapter_covers_the_editing_guide() -> None:
    editing = next(n for n in guide_notes(_keys, _caps) if n.title == EDITING_TITLE)
    text = "\n".join(_shown(editing.nodes))
    for group in EDITING_GUIDE:
        assert group.title in text
        for row in group.rows:
            assert row.text in text
            assert row_how(row, _keys, _caps) in text
    groups = editing_nodes(_keys, _caps)  # each a heading with one table of what and how
    assert list(editing.nodes[-len(groups) :]) == groups
    assert [[n.type for n in g.children] for g in groups] == [[NodeType.TABLE]] * len(groups)


def test_keys_are_filled_in_and_nothing_is_left_as_a_placeholder() -> None:
    notes = [n for n in guide_notes(_keys, _caps) if n.title != LATEX_TITLE]  # LaTeX has braces
    text = "\n".join(t for n in notes for t in _shown(n.nodes))
    assert "<edit>" in text and "<help>" in text and "<save>" in text
    assert "[Alt+Up]" in text  # the sidebar's own keys, written for the platform
    assert "{" not in text and "}" not in text


def _walk(nodes: tuple[GuideNode, ...]) -> list[GuideNode]:
    return [n for node in nodes for n in (node, *_walk(node.children))]


def _forest_texts(forest: list[TreeNode]) -> list[str]:
    return [t for tn in forest for t in (tn.node.content, *_forest_texts(tn.children))]


def test_the_notebook_is_stored_as_real_nodes(tmp_path: Path) -> None:
    repo = Repository(connect())
    notes = guide_notes(_keys, _caps)
    notebook = create_guide_notebook(repo, notes, library_dir=tmp_path, pictures=PICTURES_DIR)
    assert notebook.name == GUIDE_NOTEBOOK_NAME
    stored = repo.list_notes(notebook.id)
    assert [n.title for n in stored] == [n.title for n in notes]
    for note, guide in zip(stored, notes, strict=True):
        assert note.source_file is None
        forest = repo.load_tree(note.id)
        assert not is_new_note(note, forest)  # opens like any saved note
        assert _forest_texts(forest) == _texts(guide.nodes)  # same order, same nesting
        nodes = [repo.get_node(i) for i in _ids(forest)]
        assert len(nodes) == count_nodes(guide.nodes)
        assert all(n is not None and n.source_page is None for n in nodes)
    boxes = [
        (tn.node.type, tn.node.style.callout, tn.node.content)
        for note in stored
        for root in repo.load_tree(note.id)
        for tn in root.walk()
        if tn.node.style.callout is not None
    ]
    assert [(t, c) for _, c, t in boxes] == [
        (n.content, n.callout) for note in notes for n in _walk(note.nodes) if n.callout
    ]
    first = repo.load_tree(stored[1].id)
    assert stored_headings(first) and all(h.children for h in stored_headings(first))
    kinds = {c.node.type for heading in stored_headings(first) for c in heading.children}
    assert kinds <= {NodeType.LINE, NodeType.IMAGE}


def stored_headings(forest: list[TreeNode]) -> list[TreeNode]:
    return [tn for tn in forest if tn.node.type is NodeType.HEADING]


def test_every_picture_of_the_guide_is_copied_and_a_missing_one_is_left_out(
    tmp_path: Path,
) -> None:
    """Task 9.18: each note has its own copies, so the sandbox never touches the app's."""
    repo = Repository(connect())
    notes = guide_notes(_keys, _caps)
    named = [n.picture for note in notes for n in _walk(note.nodes) if n.picture]
    assert named and len(named) == len(set(named))
    book = create_guide_notebook(repo, notes, library_dir=tmp_path, pictures=PICTURES_DIR)

    def pictures(notebook_id: int) -> list[str]:
        rows = [
            tn.node
            for note in repo.list_notes(notebook_id)
            for root in repo.load_tree(note.id)
            for tn in root.walk()
        ]
        assert [r for r in rows if r.type is NodeType.IMAGE] == [r for r in rows if r.image_path]
        return [r.image_path for r in rows if r.image_path]

    stored = pictures(book.id)
    assert [Path(path).name for path in stored] == named
    assert all((tmp_path / path).is_file() for path in stored)
    # With no pictures to copy the guide is made all the same, without them.
    bare = create_guide_notebook(repo, notes, library_dir=tmp_path, pictures=tmp_path / "none")
    assert pictures(bare.id) == []


def _ids(forest: list[TreeNode]) -> list[int]:
    return [i for tn in forest for i in (tn.node.id, *_ids(tn.children))]


def test_a_failure_leaves_no_half_made_notebook(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = Repository(connect())
    calls = 0
    real = repo.add_node

    def failing(*args: object, **kwargs: object) -> object:
        nonlocal calls
        calls += 1
        if calls == 20:
            raise RuntimeError("disk full")
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(repo, "add_node", failing)
    with pytest.raises(RuntimeError):
        create_guide_notebook(repo, guide_notes(_keys, _caps))
    assert repo.list_notebooks() == []


def test_the_guide_warns_that_imports_need_checking() -> None:
    notes = {n.title: n for n in guide_notes(lambda name: name, lambda text: text)}

    def text(title: str) -> str:
        return " ".join(_texts(notes[title].nodes))

    welcome = text("Welcome")
    assert "not perfect" in welcome and "adjust and edit" in welcome
    imported = text("Import a lecture")
    assert "pdf_mode" in imported  # the keys to show the PDF beside the note
    assert "won't always guess right" in imported and "Fix those as you read" in imported
