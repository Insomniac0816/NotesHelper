"""Charts in the library (task 9.21): through Save, drafts, version history, copy and paste, a
copied notebook and a backup, on a concept map, and in both exports. Nothing here needed a
migration: a chart is kept where a graph is."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pypdfium2.raw as raw
import pytest
from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from notes_helper.core import clipboard, toolbar
from notes_helper.core.board import Card
from notes_helper.core.chart import Chart, ChartKind
from notes_helper.core.graph import Graph, GraphLine
from notes_helper.core.history import SetGraph
from notes_helper.core.markdown import to_markdown
from notes_helper.core.model import Node, NodeType
from notes_helper.core.table import Table
from notes_helper.core.theme_styles import STYLES, AccentName, StyleName
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.db.backup import DATABASE, apply_pending_restore, create_backup, stage_restore
from notes_helper.db.export import export_note
from notes_helper.db.files import duplicate_notebook
from notes_helper.ui.chart.drawing import drawing_png
from notes_helper.ui.chart.painter import paint_chart
from notes_helper.ui.graph.painter import GraphLook
from notes_helper.ui.reader.pdf_export import PdfLook, paper_tokens, write_pdf
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from notes_helper.ui.workshop.card_art import CHART_WIDTH, CardArt
from pdf_builder import open_pdf

TABLE = Table((("pH", "Rate"), ("4", "8"), ("7", "72"), ("9", "24")))
BARS = Chart(ChartKind.BAR, TABLE).to_json()
PIE = Chart(ChartKind.PIE, TABLE).to_json()
WAVE = Graph((GraphLine("y = sin(x)", "green"),)).to_json()


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(connect(tmp_path / DATABASE))


@pytest.fixture
def note(repo: Repository) -> int:
    book = repo.create_notebook("Biology")
    made = repo.create_note(book.id, "Enzymes")
    repo.add_node(made.id, NodeType.LINE, "Before")
    repo.add_node(made.id, NodeType.IMAGE, "Fastest near 7", graph=BARS)
    repo.add_node(made.id, NodeType.LINE, "After")
    return made.id


def charts(repo: Repository, note_id: int) -> list[Node]:
    nodes = [i.node for top in repo.load_tree(note_id) for i in top.walk()]
    return [n for n in nodes if n.graph is not None]


def test_it_is_searched_by_its_caption_never_its_numbers(repo: Repository, note: int) -> None:
    (node,) = charts(repo, note)
    assert node.image_path is None and node.graph == BARS
    assert [found.id for found in repo.search("fastest")] == [node.id]
    assert repo.search("Rate") == [] and repo.search("72") == []


def test_a_draft_and_an_old_version_keep_it(repo: Repository, note: int) -> None:
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = charts(repo, note)
    repo.save_tree(note, tree, title="Enzymes")
    edited = SetGraph(node.id, PIE).apply(tree)
    repo.save_draft(note, "Enzymes", edited)
    draft = repo.load_draft(note)
    assert draft is not None and [n.graph for n in draft.nodes if n.graph] == [PIE]
    repo.save_tree(note, edited, title="Enzymes")
    assert charts(repo, note)[0].graph == PIE
    repo.restore_version(repo.list_versions(note)[-1].id)
    assert charts(repo, note)[0].graph == BARS


def test_a_backup_and_a_copy_of_the_notebook_have_it(
    repo: Repository, note: int, tmp_path: Path
) -> None:
    source = repo.get_note(note)
    assert source is not None
    copy = duplicate_notebook(repo, source.notebook_id, tmp_path)
    (copied,) = charts(repo, repo.list_notes(copy.id)[0].id)
    assert copied.graph == BARS
    (tmp_path / "out").mkdir()
    made = create_backup(tmp_path, tmp_path / "out" / "b.zip")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    stage_restore(made, fresh)
    result = apply_pending_restore(fresh)
    assert result is not None and result.restored is not None
    restored = Repository(connect(fresh / DATABASE))
    assert [n.graph for n in charts(restored, note)] == [BARS]


def test_undo_says_chart(repo: Repository, note: int) -> None:
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = charts(repo, note)
    (change,) = toolbar.edit_graph(tree, node.id, PIE)
    assert change.label == "Edit chart"
    assert toolbar.new_graph(tree, node.id, -1, note, BARS).label == "Insert chart"
    assert toolbar.new_graph(tree, node.id, -1, note, WAVE).label == "Insert graph"


def test_copied_rows_carry_it(repo: Repository, note: int) -> None:
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = charts(repo, note)
    copied = clipboard.copy_rows(tree, [node.id], lambda _path: None)
    assert copied is not None
    text = clipboard.to_json(copied)
    back = clipboard.from_json(text)
    assert back is not None
    (pasted,) = clipboard.paste_nodes(
        back, note_id=note, new_id=lambda: -5, picture=lambda _node: None
    )
    assert pasted.graph == BARS and pasted.image_path is None  # not read as an empty graph
    data = json.loads(text)
    data["nodes"][0]["content"] = ""
    other_apps = clipboard.from_json(json.dumps(data))
    assert other_apps is not None
    assert "[Bar chart of Rate, by pH: 4, 8;" in clipboard.plain_text(other_apps)


# Exports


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
    repo.add_node(note, NodeType.IMAGE, "", graph=PIE)
    repo.add_node(note, NodeType.IMAGE, "A wave", graph=WAVE)
    paper = GraphLook.of(_look().tokens)
    out = tmp_path / "out"
    result = export_note(repo, note, tmp_path, out, draw_graph=lambda g: drawing_png(g, paper))
    text = result.markdown.read_text(encoding="utf-8")
    links = re.findall(r"\]\((images/[^)]+)\)", text)
    assert links == [f"images/enzymes-{n}.png" for n in ("chart-1", "chart-2", "graph-1")]
    assert "Pie chart of Rate" in text  # without a caption, what it draws
    blue = QColor(paper.lines["blue"])
    for link in links[:2]:
        image = QImage(str(out / link))
        assert image.width() >= 900 and image.pixelColor(2, 2) == QColor(paper.ground)
        colours = {image.pixel(x, y) for x in range(0, image.width(), 9) for y in range(0, 700, 9)}
        assert blue.rgb() in colours
    assert to_markdown(repo.load_tree(note)).count("Picture missing") == 3  # none drawn


def test_pdf_export_draws_it_as_lines_and_text(
    qapp: QApplication, repo: Repository, note: int, tmp_path: Path
) -> None:
    target = tmp_path / "n.pdf"
    assert not write_pdf(repo.load_tree(note), tmp_path, target, _look()).missing
    with open_pdf(target) as document:
        kinds = [item.type for item in document[0].get_objects(max_depth=10)]
        text = document[0].get_textpage().get_text_range()
    assert raw.FPDF_PAGEOBJ_IMAGE not in kinds  # never a picture: sharp at any zoom
    assert "72" in text and "Rate" in text and "pH" in text
    assert text.index("Before") < text.index("72") < text.index("Fastest") < text.index("After")


# Drawn


def test_a_concept_map_card_shows_it(qapp: QApplication) -> None:
    art = CardArt(Card(1, 0, 0, "", None, NodeType.IMAGE, None, BARS), None, QFont(), Path)
    assert art.size.width() >= CHART_WIDTH


HARD = (
    Chart(),
    Chart(ChartKind.PIE, Table((("", ""), ("", "5")))),
    Chart(ChartKind.PIE, Table((("", "n"), *((f"long name {i}" * 9, f"{i}") for i in range(9))))),
    Chart(ChartKind.PIE, Table((("", "n"), ("a", "1"), ("b", "-1")))),
    Chart(ChartKind.LINE, Table((("", *"abcde"), *((str(i), *["7"] * 5) for i in range(50))))),
    Chart(ChartKind.BAR, Table((("x", *"abcde"), *((str(i), *["-7"] * 5) for i in range(50))))),
    Chart(ChartKind.BAR, Table((("x" * 200, "y" * 200), ("z" * 200, "0")))),
    Chart(ChartKind.BAR, Table((("", "n"), ("a", "0.000001"), ("b", "-999,999,999,999")))),
)


@pytest.mark.parametrize("chart", HARD)
@pytest.mark.parametrize("size", [(480, 300), (60, 38), (612, 560)])
def test_hard_charts_can_be_drawn(qapp: QApplication, chart: Chart, size: tuple[int, int]) -> None:
    """At every size, in each style's light and dark version for one of them."""
    image = QImage(*size, QImage.Format.Format_RGB32)
    for style in STYLES.values() if size == (480, 300) else [STYLES[StyleName.DEFAULT]]:
        for light in (True, False):
            painter = QPainter(image)
            assert painter.isActive()
            look = GraphLook.of(style.tokens(light=light))
            paint_chart(painter, QRectF(image.rect()), chart, look)
            painter.end()
