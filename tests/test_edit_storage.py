"""Storing edit mode (task 4.1): Save writes an edited tree back as the note's nodes, and
autosave keeps a draft that survives a crash. In-memory database."""

from __future__ import annotations

import pytest

from notes_helper.core.history import (
    DropBlock,
    EditSession,
    Insert,
    Merge,
    Rename,
    SetContent,
    Split,
)
from notes_helper.core.model import NodeType, Style
from notes_helper.core.tree import Tree, change_type, drop_block, insert, move, set_style
from notes_helper.db import Repository, connect
from test_tree import node


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


def _note(repo: Repository) -> tuple[int, dict[str, int]]:
    notebook = repo.create_notebook("Computer organisation")
    note = repo.create_note(notebook.id, "Memory")
    ids: dict[str, int] = {}
    ids["chapter"] = repo.add_node(note.id, NodeType.CHAPTER, "Memory", source_page=1).id
    ids["a"] = repo.add_node(note.id, NodeType.BLOCK, "Location", parent_id=ids["chapter"]).id
    ids["a1"] = repo.add_node(note.id, NodeType.LINE, "Internal", parent_id=ids["a"]).id
    ids["a2"] = repo.add_node(note.id, NodeType.LINE, "External", parent_id=ids["a"]).id
    ids["b"] = repo.add_node(note.id, NodeType.BLOCK, "Capacity", parent_id=ids["chapter"]).id
    ids["b1"] = repo.add_node(note.id, NodeType.LINE, "Bytes", parent_id=ids["b"]).id
    return note.id, ids


def _tree(repo: Repository, note_id: int) -> Tree:
    return Tree.from_forest(repo.load_tree(note_id))


def _same(stored: Tree, edited: Tree, ids: dict[int, int]) -> None:
    """``stored`` is ``edited`` with its new ids replaced by real ones."""

    def real(node_id: int | None) -> int | None:
        return None if node_id is None else ids.get(node_id, node_id)

    expected = [(real(n.id), real(n.parent_id), n.position, n) for n in edited.walk()]
    got = [(n.id, n.parent_id, n.position, n) for n in stored.walk()]
    assert [e[:3] for e in expected] == [g[:3] for g in got]
    for (_, _, _, e), (_, _, _, g) in zip(expected, got, strict=True):
        assert (e.type, e.content, e.style, e.source_page, e.image_path) == (
            g.type,
            g.content,
            g.style,
            g.source_page,
            g.image_path,
        )


def test_save_tree_writes_every_kind_of_change(repo: Repository) -> None:
    note_id, ids = _note(repo)
    session = EditSession(_tree(repo, note_id), title="Memory", note_id=note_id)
    new = session.new_id()
    session.push(Split(ids["a1"], 3, new))
    deeper = session.new_id()
    session.push(Insert(node(deeper, "Child of new", note_id=note_id), new))
    session.push(Merge(ids["b"], ids["a2"]))  # b1 moves under a2, b is deleted
    session.push(SetContent(ids["a"], "Where"))
    tree = set_style(session.tree, ids["a2"], Style(colour="red"))
    tree = change_type(tree, ids["a"], NodeType.HEADING)
    ids_map = repo.save_tree(note_id, tree)
    assert set(ids_map) == {new, deeper}
    assert all(real > 0 for real in ids_map.values())
    _same(_tree(repo, note_id), tree, ids_map)
    assert repo.get_node(ids["b"]) is None
    assert repo.search("Child", note_id)[0].id == ids_map[deeper]


def test_a_node_moved_out_of_a_deleted_parent_survives(repo: Repository) -> None:
    note_id, ids = _note(repo)
    tree = _tree(repo, note_id)
    tree = move(tree, ids["a1"], ids["b"])
    tree = drop_block(tree, ids["a"])
    repo.save_tree(note_id, tree)
    stored = _tree(repo, note_id)
    assert stored == tree
    assert repo.get_node(ids["a1"]) is not None


def test_save_tree_sets_the_title_and_drops_the_draft(repo: Repository) -> None:
    note_id, ids = _note(repo)
    session = EditSession(_tree(repo, note_id), title="Memory", note_id=note_id)
    session.push(Rename("Memory Systems"))
    repo.save_draft(note_id, session.title, session.tree)
    repo.save_tree(note_id, session.tree, title=session.title)
    note = repo.get_note(note_id)
    assert note is not None and note.title == "Memory Systems"
    chapter = repo.get_node(ids["chapter"])
    assert chapter is not None and chapter.content != "Memory Systems"  # the title only
    assert repo.load_draft(note_id) is None


def test_save_tree_refuses_another_notes_nodes(repo: Repository) -> None:
    note_id, _ = _note(repo)
    other = repo.create_note(repo.list_notebooks()[0].id, "Other")
    stranger = repo.add_node(other.id, NodeType.LINE, "Not yours")
    tree = insert(_tree(repo, note_id), node(stranger.id, "x", note_id=note_id))
    before = _tree(repo, note_id)
    with pytest.raises(ValueError):
        repo.save_tree(note_id, tree)
    assert _tree(repo, note_id) == before
    with pytest.raises(ValueError):
        repo.save_tree(other.id, before)


def test_saving_an_empty_tree_deletes_every_node(repo: Repository) -> None:
    note_id, _ = _note(repo)
    repo.save_tree(note_id, Tree())
    assert repo.load_tree(note_id) == []


def test_a_draft_round_trips_with_new_ids_and_styles(repo: Repository) -> None:
    note_id, ids = _note(repo)
    session = EditSession(_tree(repo, note_id), title="Memory", note_id=note_id)
    session.push(Split(ids["a1"], 2, session.new_id()))
    tree = set_style(session.tree, ids["a1"], Style(size="large"))
    repo.save_draft(note_id, "Draft title", tree)
    repo.save_draft(note_id, "Later title", tree)  # replaces
    draft = repo.load_draft(note_id)
    assert draft is not None
    assert draft.title == "Later title" and draft.note_id == note_id
    assert Tree(draft.nodes) == tree
    assert list(Tree(draft.nodes).walk()) == list(tree.walk())
    repo.delete_draft(note_id)
    assert repo.load_draft(note_id) is None
    repo.delete_draft(note_id)  # no draft: nothing to do


def test_a_draft_goes_with_its_note(repo: Repository) -> None:
    note_id, _ = _note(repo)
    repo.save_draft(note_id, "Memory", _tree(repo, note_id))
    repo.delete_note(note_id)
    count = repo._conn.execute("SELECT COUNT(*) FROM note_drafts").fetchone()[0]
    assert count == 0


def test_drafts_are_not_searched(repo: Repository) -> None:
    note_id, ids = _note(repo)
    session = EditSession(_tree(repo, note_id), title="Memory", note_id=note_id)
    session.push(SetContent(ids["a1"], "zebra"))
    repo.save_draft(note_id, session.title, session.tree)
    assert repo.search("zebra") == []


def test_undo_past_a_save_stores_a_deleted_node_again_with_its_children(
    repo: Repository,
) -> None:
    """Task 6.10: a node a Save deleted comes back by undo; the next Save stores it
    (with its children) as new nodes, and the history follows their new ids."""
    note_id, ids = _note(repo)
    session = EditSession(_tree(repo, note_id), title="Memory")
    session.push(DropBlock(ids["a"]))
    repo.save_tree(note_id, session.save())
    assert ids["a"] not in _tree(repo, note_id)

    session.history.undo()  # past the Save: "Location" and its two lines are back
    assert session.history.undo_label is None
    tree = session.save()
    back = [n for n in tree.walk() if n.content in ("Location", "Internal", "External")]
    assert all(n.id < 0 for n in back)  # stored as new nodes
    new_ids = repo.save_tree(note_id, tree)
    session.renumber(new_ids)
    stored = _tree(repo, note_id)
    assert stored == session.tree == session.snapshot
    location = next(n.id for n in stored.walk() if n.content == "Location")
    assert [n.content for n in stored.walk(location)] == ["Internal", "External"]
    session.history.redo()  # drop it again, under its new id
    repo.save_tree(note_id, session.save())
    assert location not in _tree(repo, note_id)
