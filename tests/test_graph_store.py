"""Graphs in the library (task 8.10): the migration, a graph in a note through Save, drafts,
version history and copies, the saved graphs and the Workshop's plane, and both exports."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pypdfium2.raw as raw
import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from notes_helper.core import clipboard, toolbar
from notes_helper.core.graph import Graph, GraphLine, View
from notes_helper.core.history import SetGraph
from notes_helper.core.markdown import to_markdown
from notes_helper.core.model import GraphPlane, Node, NodeType, Style, TreeNode
from notes_helper.core.theme_styles import AccentName, StyleName
from notes_helper.core.tree import Tree, TreeError, change_type, split
from notes_helper.db import Repository, connect
from notes_helper.db.export import export_note
from notes_helper.db.files import duplicate_notebook
from notes_helper.db.migrations import MIGRATIONS, migrate
from notes_helper.ui.graph.painter import GraphLook, graph_png
from notes_helper.ui.reader.pdf_export import PdfLook, paper_tokens, write_pdf
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from pdf_builder import open_pdf

PARABOLA = Graph((GraphLine("y = x^2"), GraphLine("(1, 1)", "red"))).to_json()
WAVE = Graph((GraphLine("y = sin(x)", "green"),), View(-4, 4, -3, 3)).to_json()


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(connect(tmp_path / "library.db"))


@pytest.fixture
def note(repo: Repository) -> int:
    book = repo.create_notebook("Calculus")
    made = repo.create_note(book.id, "Functions")
    repo.add_node(made.id, NodeType.LINE, "Before")
    repo.add_node(made.id, NodeType.IMAGE, "A parabola", graph=PARABOLA)
    repo.add_node(made.id, NodeType.LINE, "After")
    return made.id


def graphs(repo: Repository, note_id: int) -> list[Node]:
    nodes = [i.node for top in repo.load_tree(note_id) for i in top.walk()]
    return [n for n in nodes if n.graph is not None]


# The migration


def test_an_older_library_gets_the_new_tables_and_keeps_its_pictures(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "library.db", isolation_level=None)
    migrate(conn, MIGRATIONS[:14])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('Old');"
        "INSERT INTO notes(notebook_id, title) VALUES (1, 'n');"
        "INSERT INTO nodes(note_id, position, type, content, image_path)"
        " VALUES (1, 0, 'image', 'c', 'notes/1/images/a.png'), (1, 1, 'line', 'x', NULL);"
    )
    assert migrate(conn) == len(MIGRATIONS) - 14
    rows = conn.execute("SELECT image_path, graph FROM nodes ORDER BY id").fetchall()
    assert rows == [("notes/1/images/a.png", None), (None, None)]
    assert conn.execute("SELECT COUNT(*) FROM saved_graphs").fetchone() == (0,)
    for bad in ("UPDATE nodes SET graph = '{}' WHERE id = 2", "UPDATE nodes SET graph = 'x'"):
        with pytest.raises(sqlite3.IntegrityError):  # only a picture row, and only JSON
            conn.execute(bad)
    conn.close()


# In a note


def test_it_is_searched_by_its_caption_never_its_source(repo: Repository, note: int) -> None:
    (node,) = graphs(repo, note)
    assert node.image_path is None and node.content == "A parabola"
    assert [found.id for found in repo.search("parabola")] == [node.id]
    assert "colour" in (node.graph or "") and repo.search("colour") == []


def test_a_draft_and_an_old_version_keep_the_graph(repo: Repository, note: int) -> None:
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = graphs(repo, note)
    repo.save_tree(note, tree, title="Functions")
    edited = SetGraph(node.id, WAVE).apply(tree)
    repo.save_draft(note, "Functions", edited)
    draft = repo.load_draft(note)
    assert draft is not None and [n.graph for n in draft.nodes if n.graph] == [WAVE]
    repo.save_tree(note, edited, title="Functions")
    assert graphs(repo, note)[0].graph == WAVE
    oldest = repo.list_versions(note)[-1]
    assert [n.graph for n in repo.version_tree(oldest.id).walk() if n.graph] == [PARABOLA]
    repo.restore_version(oldest.id)
    assert graphs(repo, note)[0].graph == PARABOLA


def test_a_version_without_graphs_is_stored_as_before(repo: Repository) -> None:
    """So a version made by 1.2 still compares equal to the note it was made from."""
    book = repo.create_notebook("B")
    made = repo.create_note(book.id, "n")
    repo.add_node(made.id, NodeType.LINE, "x")
    version = repo.add_version(made.id)
    (data,) = repo._conn.execute(
        "SELECT data FROM note_versions WHERE id = ?", (version.id,)
    ).fetchone()
    assert "graph" not in json.loads(data)["nodes"][0]


def test_a_copy_of_the_notebook_has_its_own_graph(
    repo: Repository, note: int, tmp_path: Path
) -> None:
    source = repo.get_note(note)
    assert source is not None
    copy = duplicate_notebook(repo, source.notebook_id, tmp_path)
    (copied,) = graphs(repo, repo.list_notes(copy.id)[0].id)
    assert copied.graph == PARABOLA and copied.id != graphs(repo, note)[0].id


def test_the_tree_commands(repo: Repository, note: int) -> None:
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = graphs(repo, note)
    with pytest.raises(TreeError):
        SetGraph(next(n.id for n in tree.walk() if n.content == "Before"), WAVE).apply(tree)
    assert toolbar.edit_graph(tree, node.id, PARABOLA) == []  # nothing changed
    assert change_type(tree, node.id, NodeType.LINE)[node.id].graph is None
    halves = split(tree, node.id, 2, -1)
    assert halves[node.id].graph == PARABOLA and halves[-1].graph is None


def test_copied_rows_carry_it_and_damaged_ones_do_no_harm(repo: Repository, note: int) -> None:
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = graphs(repo, note)
    copied = clipboard.copy_rows(tree, [node.id], lambda _path: None)
    assert copied is not None
    text = clipboard.to_json(copied)
    back = clipboard.from_json(text)
    assert back is not None

    def no_picture(_node: clipboard.CopiedNode) -> str | None:
        raise AssertionError("a graph has no picture file")

    (pasted,) = clipboard.paste_nodes(back, note_id=note, new_id=lambda: -5, picture=no_picture)
    assert pasted.graph == PARABOLA and pasted.image_path is None
    data = json.loads(text)
    data["nodes"][0]["graph"] = "{broken"
    broken = clipboard.from_json(json.dumps(data))
    assert broken is not None and json.loads(broken.nodes[0].graph or "")


# Saved graphs and the Workshop's plane


def test_saved_graphs(repo: Repository) -> None:
    first = repo.add_saved_graph("Parabola", PARABOLA)
    second = repo.add_saved_graph("Wave", WAVE)
    assert [g.name for g in repo.list_saved_graphs()] == ["Wave", "Parabola"]
    repo._conn.execute("UPDATE saved_graphs SET updated_at = '2020-01-01T00:00:00Z'")
    repo.update_saved_graph(first.id, WAVE)
    assert [g.name for g in repo.list_saved_graphs()] == ["Parabola", "Wave"]
    assert repo.rename_saved_graph(second.id, "Sine").name == "Sine"
    assert [g.name for g in repo.list_saved_graphs()] == ["Parabola", "Sine"]  # not a change


def test_a_deleted_graph_comes_back_as_it_was_and_its_number_is_not_used_again(
    repo: Repository,
) -> None:
    saved = repo.add_saved_graph("Parabola", PARABOLA)
    repo.set_graph_plane(GraphPlane(PARABOLA, saved.id))
    repo.delete_saved_graph(saved.id)
    assert repo.list_saved_graphs() == []
    assert repo.graph_plane() == GraphPlane(PARABOLA, None)
    other = repo.add_saved_graph("Another", WAVE)
    assert other.id != saved.id
    assert repo.restore_saved_graph(saved) == saved


def test_the_plane_is_one_and_is_kept(repo: Repository) -> None:
    assert repo.graph_plane() is None
    repo.set_graph_plane(GraphPlane(PARABOLA))
    repo.set_graph_plane(GraphPlane(WAVE, None, "\\addplot {"))
    assert repo.graph_plane() == GraphPlane(WAVE, None, "\\addplot {")


# Markdown


def node(content: str, graph: str | None = PARABOLA) -> TreeNode:
    return TreeNode(Node(7, 1, None, 0, NodeType.IMAGE, content, Style(), None, None, graph=graph))


def test_markdown_names_the_picture() -> None:
    images = {"graph:7": "images/n-graph-1.png"}
    with_caption = to_markdown([node("A parabola")], images)
    assert with_caption == "![A parabola](images/n-graph-1.png)\\\n*A parabola*\n"
    assert "Graph of" in to_markdown([node("")], images)  # what it draws, for a screen reader
    assert to_markdown([node("A parabola")]) == "*Picture missing: A parabola*\n"


def _look() -> PdfLook:
    load_maths_fonts()
    return PdfLook(
        tokens=paper_tokens(StyleName.DEFAULT, AccentName.OWN),
        family="Arial",
        math_font=math_font_file(),
    )


def test_markdown_export_writes_it_as_a_picture(
    qapp: QApplication, repo: Repository, note: int, tmp_path: Path
) -> None:
    repo.add_node(note, NodeType.IMAGE, "", graph=WAVE)
    paper = GraphLook.of(_look().tokens)
    out = tmp_path / "out"
    result = export_note(repo, note, tmp_path, out, draw_graph=lambda g: graph_png(g, paper))
    text = result.markdown.read_text(encoding="utf-8")
    links = re.findall(r"\]\((images/[^)]+)\)", text)
    assert links == ["images/functions-graph-1.png", "images/functions-graph-2.png"]
    assert not result.missing and "Picture missing" not in text
    for link in links:
        image = QImage(str(out / link))
        assert image.width() >= 900  # sharp on a high-density screen
        assert image.pixelColor(image.width() // 4, image.height() // 5).lightnessF() > 0.8


# PDF


def test_pdf_export_draws_it_as_lines_and_text(
    qapp: QApplication, repo: Repository, note: int, tmp_path: Path
) -> None:
    target = tmp_path / "n.pdf"
    result = write_pdf(repo.load_tree(note), tmp_path, target, _look())
    assert not result.missing
    with open_pdf(target) as document:
        kinds = [item.type for item in document[0].get_objects(max_depth=10)]
        text = document[0].get_textpage().get_text_range()
    assert raw.FPDF_PAGEOBJ_IMAGE not in kinds  # never a picture: sharp at any zoom
    assert kinds.count(raw.FPDF_PAGEOBJ_PATH) > 10
    assert "A parabola" in text and "−4" in text  # noqa: RUF001 (the axis numbers)
    assert text.index("Before") < text.index("A parabola") < text.index("After")
