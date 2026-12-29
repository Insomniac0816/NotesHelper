"""Links between notes (task 9.9): the mark, titles that follow, storage and copies."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from notes_helper.core import marks as fmt
from notes_helper.core.clipboard import copy_rows, paste_nodes
from notes_helper.core.history import DropBlock, EditSession, SetContent, Split, relinked
from notes_helper.core.links import (
    MAX_TITLE,
    Choices,
    LinkTarget,
    best,
    choices_in,
    fits,
    from_each_note,
    retitled,
    snippet,
    sound_links,
    typed_opener,
    with_link,
)
from notes_helper.core.markdown import to_markdown
from notes_helper.core.marks import Format, Link, Mark, link_marks
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Tree, set_content
from notes_helper.db.connection import connect
from notes_helper.db.files import duplicate_notebook
from notes_helper.db.repository import Repository


def node(
    id: int,
    content: str = "",
    type: NodeType = NodeType.LINE,
    *,
    parent: int | None = None,
    position: int | None = None,
    marks: fmt.Marks = (),
) -> Node:
    return Node(
        id=id,
        note_id=1,
        parent_id=parent,
        position=id if position is None else position,
        type=type,
        content=content,
        style=Style(),
        source_page=None,
        image_path=None,
        marks=marks,
    )


def linking(
    id: int, before: str, title: str, target: int, after: str = "", position: int | None = None
) -> Node:
    marks = (Mark(len(before), len(before) + len(title), Link(target)),)
    return node(id, before + title + after, marks=marks, position=position)


def links(item: Node) -> list[tuple[str, int]]:
    return [(item.content[s:e], target) for s, e, target in link_marks(item.marks)]


def small_tree() -> Tree:
    return Tree(
        [node(1, "Capacity", NodeType.HEADING), linking(2, "See ", "Capacity", 1, " first")]
    )


# The mark


def test_link_mark_is_stored_with_its_target_and_read_back() -> None:
    marks = (Mark(0, 4, Format.BOLD), Mark(2, 6, Link(57)))
    text = fmt.to_json(marks)
    assert text == '[[0,4,"bold"],[2,6,"link",57]]'
    assert fmt.from_json(text) == marks


@pytest.mark.parametrize("bad", ['[[0,4,"link"]]', '[[0,4,"bold",5]]', '[[0,4,"link","5"]]'])
def test_bad_link_mark_is_refused(bad: str) -> None:
    with pytest.raises(ValueError):
        fmt.from_json(bad)


def test_link_goes_with_other_formats_and_is_one_to_a_character() -> None:
    marks = fmt.normalise((Mark(0, 5, Link(9)), Mark(0, 5, Link(3)), Mark(0, 5, Format.BOLD)), 5)
    assert marks == (Mark(0, 5, Format.BOLD), Mark(0, 5, Link(3)))


def test_link_cut_in_two_is_plain_text() -> None:
    marks = (Mark(4, 12, Link(1)),)
    assert fmt.cut(marks, 0, 8) == ()
    assert fmt.cut(marks, 4, 20) == (Mark(0, 8, Link(1)),)
    tree = EditSession(small_tree(), note_id=1).push(Split(2, 7, -1))
    assert (links(tree[2]), links(tree[-1])) == ([], [])
    assert (tree[2].content, tree[-1].content) == ("See Cap", "acity first")


def test_text_changed_inside_a_link_is_plain_and_beside_it_is_not() -> None:
    tree = small_tree()
    assert links(set_content(tree, 2, "See Capcity first")[2]) == []
    assert links(set_content(tree, 2, "Now see Capacity first")[2]) == [("Capacity", 1)]
    # The editor gives the marks itself: what is left of a link is still no link.
    partly = set_content(tree, 2, "See Capa first", (Mark(4, 8, Link(1)),))
    assert links(partly[2]) == []


# Titles that follow


def test_link_shows_the_new_title_in_the_same_undo_step() -> None:
    session = EditSession(small_tree(), note_id=1)
    session.push(SetContent(1, "Capacity and words"))
    assert session.tree[2].content == "See Capacity and words first"
    assert links(session.tree[2]) == [("Capacity and words", 1)]
    session.history.undo()
    assert session.tree == small_tree()
    session.history.redo()
    assert links(session.tree[2]) == [("Capacity and words", 1)]


def test_emptied_title_leaves_the_link_and_the_next_one_shows() -> None:
    session = EditSession(small_tree(), note_id=1)
    session.push(SetContent(1, ""))
    assert links(session.tree[2]) == [("Capacity", 1)]
    session.push(SetContent(1, "S"))
    assert links(session.tree[2]) == [("S", 1)]


def test_long_title_is_cut_and_line_breaks_are_spaces() -> None:
    session = EditSession(small_tree(), note_id=1)
    session.push(SetContent(1, "Two\nlines"))
    assert links(session.tree[2]) == [("Two lines", 1)]
    session.push(SetContent(1, "x" * 300))
    assert len(links(session.tree[2])[0][0]) == MAX_TITLE


def test_title_with_a_link_is_passed_on_and_a_circle_ends() -> None:
    a = replace(linking(1, "A ", "B", 2), type=NodeType.HEADING)
    b = replace(linking(2, "B ", "A", 1), type=NodeType.HEADING)
    session = EditSession(Tree([a, b, linking(3, "", "B A", 2)]), note_id=1)
    marks = session.tree[1].marks
    session.push(SetContent(1, "A B now", marks=marks))
    assert session.tree[1].content == "A B now"  # as it was typed
    assert session.tree[2].content == "B A B now"
    assert session.tree[3].content == "B A B now"


def test_retitled_keeps_other_formats_in_place() -> None:
    marks = (Mark(0, 3, Format.BOLD), Mark(4, 6, Link(1)), Mark(6, 9, Format.ITALIC))
    content, moved = retitled("one ab xy", marks, {1: "longer"})
    assert content == "one longer xy"
    assert moved == (
        Mark(0, 3, Format.BOLD),
        Mark(4, 10, Link(1)),
        Mark(10, 13, Format.ITALIC),
    )


def test_two_links_in_a_row_both_change() -> None:
    marks = (Mark(0, 1, Link(1)), Mark(2, 3, Link(5)), Mark(4, 5, Link(1)))
    content, moved = retitled("a b a", marks, {1: "one"})
    assert content == "one b one"
    assert [m.start for m in moved] == [0, 4, 6]


# Making one


def test_brackets_open_a_link_as_pinyin_types_them_too() -> None:
    assert typed_opener("see [[", 6) == 4
    assert typed_opener("see \u3010\u3010", 6) == 4
    assert typed_opener("see [", 5) is None


def test_brackets_become_the_link_and_marks_after_it_move() -> None:
    text, marks = with_link("see [[cap now", (Mark(10, 13, Format.BOLD),), 4, 9, 7, "Capacity")
    assert text == "see Capacity now"
    assert marks == (Mark(4, 12, Link(7)), Mark(13, 16, Format.BOLD))


def test_choices_are_titled_rows_with_the_best_first() -> None:
    tree = Tree(
        [
            node(1, "Unit capacity", NodeType.HEADING),
            node(2, "Capacity", NodeType.BLOCK),
            node(3, "capacity in a line"),
            node(4, "", NodeType.BLOCK),
            node(5, "Speed", NodeType.CHAPTER),
        ]
    )
    place = LinkTarget(0, "", 1, "Memory", 1, "Computers")
    assert [t.node_id for t in choices_in(tree, "cap", place).targets] == [2, 1]
    assert [t.node_id for t in choices_in(tree, "cap", place, skip=2).targets] == [1]
    assert [t.node_id for t in choices_in(tree, "memory spe", place).targets] == [5]
    assert fits("", "Anything", "")


def some(note: int, count: int) -> list[LinkTarget]:
    return [
        LinkTarget(note * 100 + i, f"Row {i}", note, f"Note {note}", 1, "") for i in range(count)
    ]


def test_a_group_says_how_many_more_there_are() -> None:
    found = best(some(1, 9), "row")
    assert len(found.targets) == 6 and found.more == 3
    assert best(some(1, 6), "row", total=40).more == 34
    assert best([], "row") == Choices()


@pytest.mark.parametrize(
    ("sizes", "shown"),
    [
        ([], []),
        ([30], [6]),
        ([30, 2], [6, 2]),
        ([30, 30, 1, 30], [3, 3, 1, 3]),
        ([5] * 20, [1] * 20),
    ],
)
def test_with_nothing_typed_every_note_has_its_first_rows(
    sizes: list[int], shown: list[int]
) -> None:
    rows = [some(note, size) for note, size in enumerate(sizes)]
    found = from_each_note([target for note in rows for target in note])
    first = [t for note, count in zip(rows, shown, strict=True) for t in note[:count]]
    assert list(found.targets) == first
    assert found.more == sum(sizes) - sum(shown)


def test_snippet_shows_the_link_of_a_long_row() -> None:
    row = linking(2, "word " * 40, "Capacity", 1, " after")
    before, title, after = snippet(row.content, row.marks, 1)
    assert (title, after) == ("Capacity", " after")
    assert before.startswith("\u2026") and len(before) <= 42


def test_markdown_writes_a_link_as_plain_text() -> None:
    assert to_markdown(small_tree().to_forest()) == "# Capacity\n\n- See Capacity first\n"


# Copying rows


def test_pasted_link_to_an_unsaved_row_holds_only_while_it_is_there() -> None:
    tree = Tree([node(-1, "New", NodeType.HEADING), linking(2, "", "New", -1)])
    copied = copy_rows(tree, [2], lambda path: None)
    assert copied is not None
    pasted = paste_nodes(copied, note_id=1, new_id=lambda: -9, picture=lambda n: None)
    assert links(sound_links(pasted, tree, same_note=True)[0]) == [("New", -1)]
    assert links(sound_links(pasted, tree, same_note=False)[0]) == []
    other = Tree([node(-1, "Another", NodeType.HEADING)])
    assert links(sound_links(pasted, other, same_note=True)[0]) == []


def test_rows_moved_to_another_note_keep_the_links_between_them() -> None:
    copied = copy_rows(small_tree(), [1, 2], lambda path: None, cut=True)
    assert copied is not None
    ids = iter((-1, -2))
    pasted = paste_nodes(copied, note_id=5, new_id=lambda: next(ids), picture=lambda n: None)
    assert links(pasted[1]) == [("Capacity", -1)]


# Storage


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(connect(tmp_path / "library.db"))


class Library:
    """A notebook with two notes and one in another notebook. ``cap``: the heading; ``near`` a
    link to it in the same note, ``next`` in the next note, ``far`` in the other notebook."""

    def __init__(self, repo: Repository) -> None:
        self.repo = repo
        self.book = repo.create_notebook("Computers").id
        self.other = repo.create_notebook("Networks").id
        self.note = repo.create_note(self.book, "Memory").id
        self.note2 = repo.create_note(self.book, "Cache").id
        self.note3 = repo.create_note(self.other, "Signals").id
        self.cap = repo.add_node(self.note, NodeType.HEADING, "Capacity").id
        self.near = self.link(self.note, "Near ", self.cap)
        self.next = self.link(self.note2, "Next ", self.cap)
        self.far = self.link(self.note3, "Far ", self.cap)

    def link(self, note_id: int, before: str, target: int) -> int:
        title = "Capacity"
        marks = (Mark(len(before), len(before) + len(title), Link(target)),)
        return self.repo.add_node(note_id, NodeType.LINE, before + title, marks=marks).id

    def tree(self, note_id: int) -> Tree:
        return Tree.from_forest(self.repo.load_tree(note_id))

    def links(self, node_id: int) -> list[tuple[str, int]]:
        found = self.repo.get_node(node_id)
        assert found is not None
        return links(found)

    def save(self, note_id: int, session: EditSession) -> dict[int, int]:
        ids = self.repo.save_tree(note_id, session.save(), came_back=session.came_back)
        session.renumber(ids)
        assert self.tree(note_id) == session.tree  # what undo goes on from is what is stored
        return ids


@pytest.fixture
def library(repo: Repository) -> Library:
    return Library(repo)


def test_saving_a_new_title_changes_the_links_in_every_note(library: Library) -> None:
    session = EditSession(library.tree(library.note), note_id=library.note)
    session.push(SetContent(library.cap, "Size"))
    library.save(library.note, session)
    for row in (library.near, library.next, library.far):
        assert library.links(row) == [("Size", library.cap)]
    assert library.repo.list_versions(library.note2) == []
    assert [n.id for n in library.repo.search("Size")] != []


def test_deleted_heading_is_lost_and_undo_past_the_save_brings_the_links_back(
    library: Library,
) -> None:
    session = EditSession(library.tree(library.note), note_id=library.note)
    session.push(DropBlock(library.cap))
    library.save(library.note, session)
    assert library.repo.link_targets([library.cap]) == {}
    assert library.links(library.next) == [("Capacity", library.cap)]  # its last title
    session.history.undo()
    library.save(library.note, session)
    new = next(n.id for n in session.tree.walk() if n.content == "Capacity")
    assert new != library.cap
    for row in (library.near, library.next, library.far):
        assert library.links(row) == [("Capacity", new)]
    assert library.repo.link_targets([library.cap])[library.cap].node_id == new


def test_restored_version_brings_the_links_back(library: Library) -> None:
    before = library.repo.add_version(library.note)
    session = EditSession(library.tree(library.note), note_id=library.note)
    session.push(DropBlock(library.cap))
    library.save(library.note, session)
    _, ids = library.repo.restore_version(before.id)
    new = ids[library.cap]
    for row in (library.near, library.next, library.far):
        assert library.links(row) == [("Capacity", new)]


def test_link_to_a_row_made_in_the_same_edit_gets_its_real_id(library: Library) -> None:
    tree = Tree(
        [
            linking(-2, "See ", "Later", -3, position=0),
            node(-3, "Later", NodeType.HEADING, position=1),
        ]
    )
    note = library.repo.create_note(library.book, "New").id
    tree = Tree(replace(n, note_id=note) for n in tree.walk())
    ids = library.repo.save_tree(note, tree)
    assert library.links(ids[-2]) == [("Later", ids[-3])]
    assert set(library.repo.backlinks(note)) == {ids[-3]}


def test_old_version_draft_and_undo_show_other_notes_as_they_are_now(library: Library) -> None:
    repo = library.repo
    version = repo.add_version(library.note2)
    repo.save_draft(library.note2, "Cache", library.tree(library.note2))
    session = EditSession(library.tree(library.note2), note_id=library.note2)
    session.push(SetContent(library.next, "Changed Capacity", marks=library_marks(library)))
    library.save(library.note2, session)
    repo.save_draft(library.note2, "Cache", session.tree)
    kept = session.kept
    assert kept is not None
    edit = EditSession(library.tree(library.note), note_id=library.note)
    edit.push(SetContent(library.cap, "Size"))
    library.save(library.note, edit)
    assert links(repo.version_tree(version.id)[library.next]) == [("Size", library.cap)]
    draft = repo.load_draft(library.note2)
    assert draft is not None and links(draft.nodes[0]) == [("Size", library.cap)]
    fresh = relinked(kept, repo.link_targets(kept.outside_links()))
    assert fresh.tree == library.tree(library.note2)
    again = EditSession(library.tree(library.note2), note_id=library.note2, kept=fresh, title="")
    assert again.history.undo()[library.next].content == "Next Size"


def library_marks(library: Library) -> fmt.Marks:
    return (Mark(8, 16, Link(library.cap)),)


def test_backlinks_list_this_note_then_the_notebook_then_the_others(library: Library) -> None:
    found = library.repo.backlinks(library.note)[library.cap]
    assert [(b.node_id, b.note, b.before, b.title) for b in found] == [
        (library.near, "Memory", "Near ", "Capacity"),
        (library.next, "Cache", "Next ", "Capacity"),
        (library.far, "Signals", "Far ", "Capacity"),
    ]


def test_choices_come_from_this_notebook_or_the_others(library: Library) -> None:
    repo = library.repo
    wave = repo.add_node(library.note3, NodeType.CHAPTER, "100% wave_form").id
    here = repo.link_choices("cap", library.note2, here=True)
    assert [t.node_id for t in here.targets] == [library.cap]
    assert repo.link_choices("cap", library.note2, here=False) == Choices()
    for query in ("100% w", "wave_", "signals", ""):
        found = repo.link_choices(query, library.note, here=False)
        assert [t.node_id for t in found.targets] == [wave] and not found.more
    assert repo.link_choices("1000", library.note, here=False) == Choices()
    skipped = repo.link_choices("", library.note, here=False, skip_notebook=library.other)
    assert skipped == Choices()


def test_a_long_note_does_not_hide_the_rest_of_the_notebook(library: Library) -> None:
    repo = library.repo
    long = repo.create_note(library.book, "Long").id
    late = repo.create_note(library.book, "Late").id
    for number in range(20):
        repo.add_node(long, NodeType.BLOCK, f"Part {number}")
    repo.add_node(late, NodeType.BLOCK, "Part of the end")
    found = repo.link_choices("", library.note, here=True)
    notes = [t.note for t in found.targets]
    assert notes.count("Long") == 6 and notes[-1] == "Late" and found.more == 14
    typed = repo.link_choices("part", library.note, here=True)
    assert len(typed.targets) == 6 and typed.more == 15


def test_deleted_note_leaves_its_links_with_their_title(library: Library) -> None:
    library.repo.delete_note(library.note)
    assert library.links(library.far) == [("Capacity", library.cap)]
    assert library.repo.link_targets([library.cap]) == {}


# A duplicated notebook


def copied_rows(library: Library, book: int) -> dict[str, Node]:
    notes = library.repo.list_notes(book)
    return {n.content.split()[0]: n for note in notes for n in library.tree(note.id).walk()}


def test_copy_leads_to_its_own_rows_and_to_other_notebooks_as_before(
    library: Library, tmp_path: Path
) -> None:
    repo = library.repo
    # A link to a later note, and one to the other notebook.
    late = repo.add_node(library.note2, NodeType.HEADING, "Capacity").id
    library.link(library.note, "Later ", late)
    outside = repo.add_node(library.note3, NodeType.HEADING, "Capacity").id
    library.link(library.note, "Outside ", outside)
    copy = duplicate_notebook(repo, library.book, tmp_path)
    rows = copied_rows(library, copy.id)
    memory, cache = repo.list_notes(copy.id)
    own = next(n for n in library.tree(memory.id).walk() if n.type is NodeType.HEADING).id
    own_late = next(n for n in library.tree(cache.id).walk() if n.type is NodeType.HEADING).id
    assert links(rows["Near"]) == [("Capacity", own)]
    assert links(rows["Next"]) == [("Capacity", own)]
    assert links(rows["Later"]) == [("Capacity", own_late)]
    assert links(rows["Outside"]) == [("Capacity", outside)]
    # The original is as it was, and the other notebook's row has a link from both.
    assert library.links(library.near) == [("Capacity", library.cap)]
    assert len(repo.backlinks(library.note3)[outside]) == 2
    # The copy's first version does not bring the original's targets back.
    first = repo.list_versions(memory.id)[-1]
    repo.restore_version(first.id)
    assert links(copied_rows(library, copy.id)["Near"]) == [("Capacity", own)]


def test_broken_link_stays_broken_in_the_copy_but_not_one_to_another_notebook(
    library: Library, tmp_path: Path
) -> None:
    repo = library.repo
    outside = repo.add_node(library.note3, NodeType.HEADING, "Capacity").id
    library.link(library.note2, "Outside ", outside)
    sessions = {}
    for note_id, row in ((library.note, library.cap), (library.note3, outside)):
        sessions[note_id] = EditSession(library.tree(note_id), note_id=note_id)
        sessions[note_id].push(DropBlock(row))
        library.save(note_id, sessions[note_id])
    copy = duplicate_notebook(repo, library.book, tmp_path)
    for note_id, session in sessions.items():
        session.history.undo()
        library.save(note_id, session)
    rows = copied_rows(library, copy.id)
    ((title, target),) = links(rows["Next"])
    assert title == "Capacity" and repo.link_targets([target]) == {}
    ((_, target),) = links(rows["Outside"])
    assert repo.link_targets([target])[target].notebook_id == library.other
