"""Repository: CRUD, cascades, tree loading and the full-text index. In-memory database."""

import sqlite3
import time

import pytest

from notes_helper.core.model import NodeType, Style, TreeNode
from notes_helper.db import NotFoundError, Repository, TreeCycleError, connect
from notes_helper.db.repository import DuplicateTagError


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


@pytest.fixture
def note_id(repo: Repository) -> int:
    notebook = repo.create_notebook("Computer organisation")
    return repo.create_note(notebook.id, "Memory", "pdfs/memory.pdf").id


def _count(repo: Repository, table: str) -> int:
    row = repo._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
    return int(row[0])


def _fts_in_sync(repo: Repository) -> None:
    # FTS5's own check: with rank = 1 it compares the index against the nodes table.
    repo._conn.execute("INSERT INTO nodes_fts(nodes_fts, rank) VALUES ('integrity-check', 1)")


def _shape(forest: list[TreeNode]) -> list[tuple[str, object]]:
    return [(t.node.content, _shape(t.children)) for t in forest]


# Notebooks and notes


def test_notebook_crud(repo: Repository) -> None:
    notebook = repo.create_notebook("Computer")
    assert (notebook.name, notebook.cover) == ("Computer", None)
    assert notebook.created_at.endswith("Z")

    renamed = repo.update_notebook(notebook.id, name="Computer science", cover="covers/a.png")
    assert (renamed.name, renamed.cover) == ("Computer science", "covers/a.png")
    assert repo.update_notebook(notebook.id, cover=None).cover is None  # None clears it
    assert repo.update_notebook(notebook.id).name == "Computer science"  # nothing to change
    assert repo.list_notebooks() == [repo.get_notebook(notebook.id)]

    repo.delete_notebook(notebook.id)
    assert repo.get_notebook(notebook.id) is None
    assert repo.list_notebooks() == []


def test_note_crud(repo: Repository) -> None:
    a, b = repo.create_notebook("A"), repo.create_notebook("B")
    note = repo.create_note(a.id, "Lecture 1", "pdfs/l1.pdf")
    assert (note.notebook_id, note.title, note.source_file) == (a.id, "Lecture 1", "pdfs/l1.pdf")
    assert repo.list_notes(a.id) == [note]

    moved = repo.update_note(note.id, notebook_id=b.id, title="Lecture one")
    assert (moved.notebook_id, moved.title, moved.source_file) == (
        b.id,
        "Lecture one",
        "pdfs/l1.pdf",
    )
    assert repo.list_notes(a.id) == []

    repo.delete_note(note.id)
    assert repo.get_note(note.id) is None


def test_notes_keep_the_order_the_student_sets(repo: Repository) -> None:
    book = repo.create_notebook("Computer Organization")
    ch10 = repo.create_note(book.id, "Chapter 10")
    ch11 = repo.create_note(book.id, "Chapter 11")
    ch4 = repo.create_note(book.id, "Chapter 4")  # uploaded later, belongs first
    before = repo.get_notebook(book.id)
    assert [n.title for n in repo.list_notes(book.id)] == ["Chapter 10", "Chapter 11", "Chapter 4"]
    moved = repo.move_note(ch4.id, 0)
    assert [n.id for n in moved] == [ch4.id, ch10.id, ch11.id]
    assert [n.id for n in repo.list_notes(book.id)] == [ch4.id, ch10.id, ch11.id]
    assert [n.id for n in repo.move_note(ch4.id, 99)] == [ch10.id, ch11.id, ch4.id]  # clamped
    assert [n.id for n in repo.move_note(ch11.id, -5)] == [ch11.id, ch10.id, ch4.id]
    assert repo.get_note(ch4.id) == ch4  # the note itself is unchanged
    after = repo.get_notebook(book.id)
    assert before is not None and after is not None and after.updated_at >= before.updated_at
    new = repo.create_note(book.id, "Chapter 12")  # a new note goes last
    assert repo.list_notes(book.id)[-1].id == new.id


def test_a_note_moved_to_another_notebook_goes_last(repo: Repository) -> None:
    a = repo.create_notebook("A")
    b = repo.create_notebook("B")
    first = repo.create_note(b.id, "B1")
    moving = repo.create_note(a.id, "A1")
    repo.update_note(moving.id, notebook_id=b.id)
    assert [n.id for n in repo.list_notes(b.id)] == [first.id, moving.id]


def test_note_needs_existing_notebook(repo: Repository) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_note(999, "Orphan")


@pytest.mark.parametrize("action", ["update", "delete"])
def test_missing_rows_raise(repo: Repository, action: str) -> None:
    with pytest.raises(NotFoundError):
        if action == "update":
            repo.update_note(999, title="x")
        else:
            repo.delete_node(999)
    with pytest.raises(NotFoundError):
        repo.update_notebook(999)


def test_deleting_notebook_deletes_notes_and_nodes(repo: Repository, note_id: int) -> None:
    root = repo.add_node(note_id, NodeType.CHAPTER, "Memory")
    repo.add_node(note_id, NodeType.LINE, "SRAM", parent_id=root.id)
    note = repo.get_note(note_id)
    assert note is not None
    repo.delete_notebook(note.notebook_id)
    assert (_count(repo, "notes"), _count(repo, "nodes")) == (0, 0)
    assert repo.search("SRAM") == []
    _fts_in_sync(repo)


# Nodes


def test_add_and_update_node_round_trips_every_field(repo: Repository, note_id: int) -> None:
    style = Style(size="large", colour="red")
    node = repo.add_node(note_id, NodeType.HEADING, "Cache", style=style, source_page=3)
    assert repo.get_node(node.id) == node
    assert (node.parent_id, node.position, node.type) == (None, 0, NodeType.HEADING)
    assert (node.style, node.source_page) == (style, 3)

    other = repo.add_node(note_id, NodeType.CHAPTER, "Memory")
    updated = repo.update_node(
        node.id,
        parent_id=other.id,
        position=5,
        type=NodeType.BLOCK,
        content="Caches",
        style=Style(colour="blue"),
        source_page=None,
    )
    assert updated == repo.get_node(node.id)
    assert (updated.parent_id, updated.position, updated.type) == (other.id, 5, NodeType.BLOCK)
    assert (updated.content, updated.style, updated.source_page) == (
        "Caches",
        Style(colour="blue"),
        None,
    )
    assert repo.update_node(node.id, parent_id=None).parent_id is None


def test_add_node_appends_after_last_sibling(repo: Repository, note_id: int) -> None:
    root = repo.add_node(note_id, NodeType.CHAPTER, "Memory")
    assert repo.add_node(note_id, NodeType.CHAPTER, "Second").position == 1
    kids = [repo.add_node(note_id, NodeType.LINE, str(i), parent_id=root.id) for i in range(3)]
    assert [k.position for k in kids] == [0, 1, 2]
    assert repo.add_node(note_id, NodeType.LINE, "x", parent_id=root.id, position=9).position == 9
    assert repo.add_node(note_id, NodeType.LINE, "y", parent_id=root.id).position == 10


def test_delete_node_deletes_subtree(repo: Repository, note_id: int) -> None:
    root = repo.add_node(note_id, NodeType.CHAPTER, "Memory")
    head = repo.add_node(note_id, NodeType.HEADING, "Cache", parent_id=root.id)
    repo.add_node(note_id, NodeType.LINE, "Hit rate", parent_id=head.id)
    sibling = repo.add_node(note_id, NodeType.HEADING, "DRAM", parent_id=root.id)
    repo.delete_node(head.id)
    assert _shape(repo.load_tree(note_id)) == [("Memory", [("DRAM", [])])]
    assert repo.get_node(sibling.id) == sibling
    _fts_in_sync(repo)


def test_parent_must_be_in_same_note(repo: Repository, note_id: int) -> None:
    note = repo.get_note(note_id)
    assert note is not None
    other_note = repo.create_note(note.notebook_id, "Other")
    foreign = repo.add_node(other_note.id, NodeType.CHAPTER, "Elsewhere")
    with pytest.raises(sqlite3.IntegrityError, match="same note"):
        repo.add_node(note_id, NodeType.LINE, "x", parent_id=foreign.id)
    local = repo.add_node(note_id, NodeType.LINE, "y")
    with pytest.raises(sqlite3.IntegrityError, match="same note"):
        repo.update_node(local.id, parent_id=foreign.id)


def test_node_cannot_move_under_itself_or_descendant(repo: Repository, note_id: int) -> None:
    a = repo.add_node(note_id, NodeType.CHAPTER, "a")
    b = repo.add_node(note_id, NodeType.HEADING, "b", parent_id=a.id)
    c = repo.add_node(note_id, NodeType.LINE, "c", parent_id=b.id)
    for target in (a, b, c):
        with pytest.raises(TreeCycleError):
            repo.update_node(a.id, parent_id=target.id)
    assert repo.get_node(a.id) == a


@pytest.mark.parametrize(
    ("column", "value"),
    [("type", "paragraph"), ("source_page", 0), ("style", "not json")],
)
def test_schema_rejects_bad_values(
    repo: Repository, note_id: int, column: str, value: object
) -> None:
    node = repo.add_node(note_id, NodeType.LINE, "x")
    with pytest.raises(sqlite3.IntegrityError):
        repo._conn.execute(f"UPDATE nodes SET {column} = ? WHERE id = ?", (value, node.id))


def test_transaction_rolls_back_everything(repo: Repository, note_id: int) -> None:
    with pytest.raises(RuntimeError), repo.transaction():
        repo.add_node(note_id, NodeType.LINE, "kept?")
        with repo.transaction():
            repo.add_node(note_id, NodeType.LINE, "nested")
        raise RuntimeError
    assert repo.load_tree(note_id) == []
    _fts_in_sync(repo)


# Tree loading


def test_load_tree_orders_siblings_by_position(repo: Repository, note_id: int) -> None:
    root = repo.add_node(note_id, NodeType.CHAPTER, "Memory")
    repo.add_node(note_id, NodeType.LINE, "second", parent_id=root.id, position=2)
    first = repo.add_node(note_id, NodeType.HEADING, "first", parent_id=root.id, position=1)
    repo.add_node(note_id, NodeType.LINE, "child", parent_id=first.id)
    repo.add_node(note_id, NodeType.CHAPTER, "Appendix")
    assert _shape(repo.load_tree(note_id)) == [
        ("Memory", [("first", [("child", [])]), ("second", [])]),
        ("Appendix", []),
    ]


def test_load_tree_only_reads_one_note(repo: Repository, note_id: int) -> None:
    note = repo.get_note(note_id)
    assert note is not None
    other = repo.create_note(note.notebook_id, "Other")
    repo.add_node(other.id, NodeType.CHAPTER, "Elsewhere")
    assert repo.load_tree(note_id) == []


def test_loading_5000_node_note_is_fast(repo: Repository, note_id: int) -> None:
    with repo.transaction():
        for c in range(50):
            chapter = repo.add_node(note_id, NodeType.CHAPTER, f"Chapter {c}", source_page=c + 1)
            for h in range(9):
                head = repo.add_node(
                    note_id, NodeType.HEADING, f"Heading {c}.{h}", parent_id=chapter.id
                )
                for line in range(10):
                    repo.add_node(
                        note_id,
                        NodeType.LINE,
                        f"Line {c}.{h}.{line} about memory",
                        parent_id=head.id,
                        style=Style(colour="red") if line == 0 else Style(),
                        source_page=c + 1,
                    )
    assert _count(repo, "nodes") == 50 * (1 + 9 * (1 + 10)) == 5000

    start = time.perf_counter()
    forest = repo.load_tree(note_id)
    elapsed = time.perf_counter() - start

    assert sum(1 for root in forest for _ in root.walk()) == 5000
    assert elapsed < 0.5, f"loading 5,000 nodes took {elapsed:.3f} s"


# Full-text search


def test_search_finds_words_and_prefixes(repo: Repository, note_id: int) -> None:
    cache = repo.add_node(note_id, NodeType.HEADING, "Cache memory")
    dram = repo.add_node(note_id, NodeType.LINE, "DRAM is dynamic memory")
    repo.add_node(note_id, NodeType.LINE, "Unrelated")
    assert {n.id for n in repo.search("memory")} == {cache.id, dram.id}
    assert [n.id for n in repo.search("dyn MEM")] == [dram.id]
    assert repo.search("   ") == []


def test_search_ignores_accents_and_fts_syntax(repo: Repository, note_id: int) -> None:
    node = repo.add_node(note_id, NodeType.LINE, 'Café "quoted" AND (stuff)')
    assert [n.id for n in repo.search("cafe")] == [node.id]
    assert [n.id for n in repo.search('"quoted AND (stuff')] == [node.id]
    assert repo.search("NOT") == []  # an operator word is just a word


def test_search_finds_words_with_subscripts_and_superscripts(
    repo: Repository, note_id: int
) -> None:
    # Imported formulas hold Unicode scripts (task 7.2), and FTS5 keeps them in the word.
    water = repo.add_node(note_id, NodeType.LINE, "Water, H₂O, is polar")
    ion = repo.add_node(note_id, NodeType.LINE, "Sulfate is SO₄²⁻ and x² is a square")
    assert [n.id for n in repo.search("H₂O")] == [water.id]
    assert [n.id for n in repo.search("SO₄²⁻")] == [ion.id]
    assert [n.id for n in repo.search("x²")] == [ion.id]


def test_search_can_be_limited_to_one_note(repo: Repository, note_id: int) -> None:
    note = repo.get_note(note_id)
    assert note is not None
    other = repo.create_note(note.notebook_id, "Other")
    here = repo.add_node(note_id, NodeType.LINE, "register file")
    repo.add_node(other.id, NodeType.LINE, "register renaming")
    assert len(repo.search("register")) == 2
    assert [n.id for n in repo.search("register", note_id=note_id)] == [here.id]


def test_fts_follows_content_edits_and_deletes(repo: Repository, note_id: int) -> None:
    node = repo.add_node(note_id, NodeType.LINE, "virtual memory")
    repo.update_node(node.id, content="paging tables")
    assert repo.search("virtual") == []
    assert [n.id for n in repo.search("paging")] == [node.id]
    repo.update_node(node.id, style=Style(size="small"))  # not a content change
    assert [n.id for n in repo.search("paging")] == [node.id]
    repo.delete_node(node.id)
    assert repo.search("paging") == []
    _fts_in_sync(repo)


# Style


def test_style_json_round_trip() -> None:
    assert Style().to_json() == "{}"
    style = Style(size="large", colour="red")
    assert Style.from_json(style.to_json()) == style
    with pytest.raises(ValueError):
        Style.from_json("[]")
    with pytest.raises(ValueError):
        Style.from_json('{"size": 12}')


# Notebook covers


@pytest.mark.parametrize(
    ("cover", "stored", "colour", "image"),
    [
        (None, None, None, None),
        ("", None, None, None),
        ("covers/cpu.png", "covers/cpu.png", None, "covers/cpu.png"),
        ("color:#1A2B3C", "color:#1a2b3c", "#1a2b3c", None),
    ],
)
def test_notebook_cover_kinds(
    repo: Repository, cover: str | None, stored: str | None, colour: str | None, image: str | None
) -> None:
    created = repo.create_notebook("A", cover)
    updated = repo.update_notebook(repo.create_notebook("B").id, cover=cover)
    for notebook in (created, updated):
        assert (notebook.cover, notebook.cover_colour, notebook.cover_image) == (
            stored,
            colour,
            image,
        )


@pytest.mark.parametrize("cover", ["color:", "color:red", "color:#12345", "color:#1234567"])
def test_bad_cover_colour_is_rejected(repo: Repository, cover: str) -> None:
    with pytest.raises(ValueError, match="color:#"):
        repo.create_notebook("A", cover)
    notebook = repo.create_notebook("B", "covers/a.png")
    with pytest.raises(ValueError, match="color:#"):
        repo.update_notebook(notebook.id, cover=cover)
    assert repo.get_notebook(notebook.id) == notebook


# Image nodes


def test_image_caption_is_searchable_but_its_path_is_not(repo: Repository, note_id: int) -> None:
    image = repo.add_node(
        note_id,
        NodeType.IMAGE,
        "Memory hierarchy pyramid",
        image_path="images/lecture-04/p3-figure1.png",
        source_page=3,
    )
    assert repo.get_node(image.id) == image
    assert image.image_path == "images/lecture-04/p3-figure1.png"
    assert [n.id for n in repo.search("hierarchy")] == [image.id]
    for path_word in ("images", "lecture", "p3", "figure1", "png", ".png"):
        assert repo.search(path_word) == [], path_word

    repo.update_node(image.id, image_path="images/renamed.png", content="Pyramid")
    assert repo.search("renamed") == []
    assert [n.id for n in repo.search("pyramid")] == [image.id]
    _fts_in_sync(repo)


def test_only_image_nodes_have_an_image_path(repo: Repository, note_id: int) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        repo.add_node(note_id, NodeType.LINE, "x", image_path="images/a.png")
    image = repo.add_node(note_id, NodeType.IMAGE, "", image_path="images/a.png")
    with pytest.raises(sqlite3.IntegrityError):
        repo.update_node(image.id, type=NodeType.LINE, image_path="images/b.png")
    assert repo.get_node(image.id) == image


# Not a table: its content must be JSON cells, which a caption is not (task 6.9).
@pytest.mark.parametrize(
    "new_type", [t for t in NodeType if t not in (NodeType.IMAGE, NodeType.TABLE)]
)
def test_changing_type_away_from_image_clears_path(
    repo: Repository, note_id: int, new_type: NodeType
) -> None:
    image = repo.add_node(note_id, NodeType.IMAGE, "Pyramid", image_path="images/a.png")
    changed = repo.update_node(image.id, type=new_type)
    assert (changed.type, changed.content, changed.image_path) == (new_type, "Pyramid", None)
    assert repo.get_node(image.id) == changed


def test_image_path_kept_when_type_stays_image(repo: Repository, note_id: int) -> None:
    image = repo.add_node(note_id, NodeType.IMAGE, "", image_path="images/a.png")
    assert repo.update_node(image.id, type=NodeType.IMAGE).image_path == "images/a.png"
    assert repo.update_node(image.id, content="Caption").image_path == "images/a.png"


def test_cover_focus_defaults_to_centre_and_round_trips(repo: Repository) -> None:
    book = repo.create_notebook("A", "a.jpg")
    assert book.cover_focus == (0.5, 0.5)
    moved = repo.update_notebook(book.id, cover_focus=(0.25, 0.0))
    assert moved.cover_focus == (0.25, 0.0) and moved.cover == "a.jpg"
    assert repo.update_notebook(book.id, name="B").cover_focus == (0.25, 0.0)
    [summary] = repo.notebook_summaries()
    assert summary.notebook.cover_focus == (0.25, 0.0)
    made = repo.create_notebook("C", "a.jpg", (0.1, 0.9))
    assert [b.cover_focus for b in repo.list_notebooks()] == [(0.25, 0.0), (0.1, 0.9)]
    assert made.cover_focus == (0.1, 0.9)


def test_cover_focus_is_kept_inside_the_picture(repo: Repository) -> None:
    book = repo.create_notebook("A", cover_focus=(-1.0, 3.0))
    assert book.cover_focus == (0.0, 1.0)
    with pytest.raises(sqlite3.IntegrityError):
        repo._conn.execute("UPDATE notebooks SET cover_x = 1.5 WHERE id = ?", (book.id,))


def test_card_colour_is_set_cleared_and_checked(repo: Repository) -> None:
    """Task 7.9: a card colour is #rrggbb in lower case, or None for the style's own."""
    book = repo.create_notebook("A")
    assert book.card_colour is None
    assert repo.update_notebook(book.id, card_colour="#ABCDEF").card_colour == "#abcdef"
    assert repo.notebook_summaries()[0].notebook.card_colour == "#abcdef"
    with pytest.raises(ValueError, match="card colour"):
        repo.update_notebook(book.id, card_colour="blue")
    assert repo.update_notebook(book.id, card_colour=None).card_colour is None


# Task 8.15: tags


def test_tags_are_created_listed_renamed_recoloured_and_deleted(repo: Repository) -> None:
    b = repo.create_tag("  exam   soon ", "tag_red")
    a = repo.create_tag("Sem 2", "tag_blue")
    assert b.name == "exam soon"
    assert repo.list_tags() == [b, a]
    assert repo.rename_tag(b.id, "Exam soon").name == "Exam soon"  # own name, new case
    assert repo.recolour_tag(b.id, "tag_green").colour == "tag_green"
    repo.delete_tag(a.id)
    assert [t.name for t in repo.list_tags()] == ["Exam soon"]
    with pytest.raises(NotFoundError):
        repo.delete_tag(a.id)


def test_tag_names_are_unique_ignoring_case(repo: Repository) -> None:
    first = repo.create_tag("Ölfeld", "tag_red")
    other = repo.create_tag("Labs", "tag_red")
    with pytest.raises(DuplicateTagError):
        repo.create_tag("ölfeld", "tag_blue")
    with pytest.raises(DuplicateTagError):
        repo.rename_tag(other.id, "ÖLFELD")
    with pytest.raises(ValueError, match="name"):
        repo.create_tag("   ", "tag_blue")
    with pytest.raises(ValueError, match="colour"):
        repo.recolour_tag(first.id, "pink")


def test_tags_go_on_and_off_without_touching_last_changed(repo: Repository) -> None:
    book = repo.create_notebook("Computer")
    other = repo.create_notebook("Physics")
    sem, exam = repo.create_tag("Sem 2", "tag_blue"), repo.create_tag("Exam", "tag_red")
    before = repo.notebook_summaries()
    time.sleep(1.1)
    repo.set_notebook_tag(book.id, sem.id, True)
    repo.set_notebook_tag(book.id, sem.id, True)  # twice is fine
    repo.set_notebook_tag(book.id, exam.id, True)
    repo.recolour_tag(sem.id, "tag_teal")
    sem = repo.rename_tag(sem.id, "Sem 3")
    summaries = {s.notebook.id: s for s in repo.notebook_summaries()}
    assert summaries[book.id].tags == (exam, sem)
    assert summaries[other.id].tags == ()
    assert [s.last_changed for s in before] == [s.last_changed for s in summaries.values()]
    assert repo.tag_notebook_count(sem.id) == 1
    repo.set_notebook_tag(book.id, exam.id, False)
    assert repo.notebook_tags(book.id) == [sem]


def test_deleting_a_tag_or_notebook_drops_only_the_links(repo: Repository) -> None:
    book = repo.create_notebook("Computer")
    tag = repo.create_tag("Sem 2", "tag_blue")
    repo.set_notebook_tag(book.id, tag.id, True)
    repo.delete_tag(tag.id)
    assert repo.get_notebook(book.id) is not None
    assert repo.notebook_tags(book.id) == []
    tag = repo.create_tag("Sem 2", "tag_blue")
    repo.set_notebook_tag(book.id, tag.id, True)
    repo.delete_notebook(book.id)
    assert repo.list_tags() == [tag]
    assert repo.tag_notebook_count(tag.id) == 0
