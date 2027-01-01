"""Geometry diagrams in the library (task 9.25): through Save, drafts, version history, copy and
paste, a copied notebook and a backup, on a concept map, in both exports and as they are drawn.
Nothing here needed a migration: a diagram is kept where a graph is."""

from __future__ import annotations

import json
import re
import time
from dataclasses import replace
from pathlib import Path

import pypdfium2.raw as raw
import pytest
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from notes_helper.core import clipboard, toolbar
from notes_helper.core import geometry as geo
from notes_helper.core.board import Card
from notes_helper.core.chart import Chart
from notes_helper.core.drawing import DrawingKind, kind_of, read_drawing
from notes_helper.core.geometry import (
    Arc,
    Arrow,
    Circle,
    Diagram,
    Edge,
    Fill,
    Line,
    Mark,
    Point,
    Polygon,
    Side8,
    Sign,
    angle,
)
from notes_helper.core.geometry_rules import Made, Rule
from notes_helper.core.graph import Graph, GraphLine, LineStyle
from notes_helper.core.history import SetGraph
from notes_helper.core.model import Node, NodeType
from notes_helper.core.theme_styles import STYLES, AccentName, StyleName
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.db.backup import DATABASE, apply_pending_restore, create_backup, stage_restore
from notes_helper.db.export import export_note
from notes_helper.db.files import duplicate_notebook
from notes_helper.ui.chart.drawing import drawing_png, drawing_size
from notes_helper.ui.diagram.painter import Scene, diagram_size, paint_diagram
from notes_helper.ui.graph.painter import NOTE_HEIGHT, NOTE_WIDTH, GraphLook
from notes_helper.ui.reader.pdf_export import PdfLook, paper_tokens, write_pdf
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from notes_helper.ui.theme import DARK
from notes_helper.ui.workshop.card_art import CardArt
from pdf_builder import open_pdf

TRIANGLE = Diagram(
    (Point("A", 0, 3, "A"), Point("B", 0, 0, "B"), Point("C", 4, 0, "C")),
    (
        Polygon(("A", "B", "C"), (Edge("3 cm"), Edge("4 cm"), Edge("5 cm", mark=Mark.ONE))),
        angle("A", "B", "C", sign=Sign.RIGHT),
        angle("A", "C", "B", label="θ"),
    ),
)
CIRCLE = Diagram(
    (Point("O", 0, 0, "O"), Point("P", 2, 0, "P"), Point("Q", 0, 2, "Q")),
    (Circle("O", 2), Line("P", "Q", Edge("chord"))),
)
SHAPES, ROUND = TRIANGLE.to_json(), CIRCLE.to_json()
# Made points, one of them with no place now, and a measure of each kind (task 10.5).
MADE = Diagram(
    (
        *TRIANGLE.points,
        Point("M", 0, 0, "M", made=Rule(Made.MIDPOINT, ("A", "C"))),
        Point("F", 0, 0, "F", made=Rule(Made.FOOT, ("B", "A", "C"))),
        Point("X", 1, 1, "X", made=Rule(Made.MEET, ("A", "M", "M", "C"))),
    ),
    (
        Polygon(("A", "B", "C"), (Edge(measured=True), Edge("4 cm"), Edge())),
        Line("B", "F", Edge(measured=True)),
        Line("B", "X"),
        replace(angle("A", "C", "B"), measured=True),
    ),
)
WAVE = Graph((GraphLine("y = sin(x)", "green"),)).to_json()


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(connect(tmp_path / DATABASE))


@pytest.fixture
def note(repo: Repository) -> int:
    book = repo.create_notebook("Maths")
    made = repo.create_note(book.id, "Triangles")
    repo.add_node(made.id, NodeType.LINE, "Before")
    repo.add_node(made.id, NodeType.IMAGE, "Not to scale", graph=SHAPES)
    repo.add_node(made.id, NodeType.LINE, "After")
    return made.id


def drawn(repo: Repository, note_id: int) -> list[Node]:
    nodes = [i.node for top in repo.load_tree(note_id) for i in top.walk()]
    return [n for n in nodes if n.graph is not None]


def test_graphs_and_charts_are_still_what_they_were() -> None:
    assert kind_of(SHAPES) is DrawingKind.DIAGRAM and read_drawing(SHAPES) == TRIANGLE
    assert kind_of(WAVE) is DrawingKind.GRAPH and read_drawing(WAVE).to_json() == WAVE
    assert kind_of(Chart().to_json()) is DrawingKind.CHART
    odd = Graph((GraphLine('"geometry"'),)).to_json()  # typed, not a key
    for source in (None, "", "{", odd, '["geometry"]'):
        assert kind_of(source) is DrawingKind.GRAPH


def test_it_is_searched_by_its_caption_never_its_labels(repo: Repository, note: int) -> None:
    (node,) = drawn(repo, note)
    assert node.image_path is None and node.graph == SHAPES
    assert [found.id for found in repo.search("scale")] == [node.id]
    assert repo.search("cm") == [] and repo.search("polygon") == []


def test_a_draft_and_an_old_version_keep_it(repo: Repository, note: int) -> None:
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = drawn(repo, note)
    repo.save_tree(note, tree, title="Triangles")
    edited = SetGraph(node.id, ROUND).apply(tree)
    repo.save_draft(note, "Triangles", edited)
    draft = repo.load_draft(note)
    assert draft is not None and [n.graph for n in draft.nodes if n.graph] == [ROUND]
    repo.save_tree(note, edited, title="Triangles")
    assert drawn(repo, note)[0].graph == ROUND
    repo.restore_version(repo.list_versions(note)[-1].id)
    assert drawn(repo, note)[0].graph == SHAPES


def test_a_backup_and_a_copy_of_the_notebook_have_it(
    repo: Repository, note: int, tmp_path: Path
) -> None:
    source = repo.get_note(note)
    assert source is not None
    copy = duplicate_notebook(repo, source.notebook_id, tmp_path)
    (copied,) = drawn(repo, repo.list_notes(copy.id)[0].id)
    assert copied.graph == SHAPES
    (tmp_path / "out").mkdir()
    made = create_backup(tmp_path, tmp_path / "out" / "b.zip")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    stage_restore(made, fresh)
    result = apply_pending_restore(fresh)
    assert result is not None and result.restored is not None
    restored = Repository(connect(fresh / DATABASE))
    assert [n.graph for n in drawn(restored, note)] == [SHAPES]


def test_what_is_made_and_measured_comes_through_all_of_it(
    repo: Repository, note: int, tmp_path: Path
) -> None:
    assert MADE.points[-1].lost and MADE.shapes[1].edge.label == "2.4"  # type: ignore[union-attr]
    source = MADE.to_json()
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = drawn(repo, note)
    made = SetGraph(node.id, source).apply(tree)
    repo.save_tree(note, made, title="Triangles")
    repo.save_tree(note, SetGraph(node.id, ROUND).apply(made), title="Triangles")
    assert drawn(repo, note)[0].graph == ROUND
    versions = [v.id for v in repo.list_versions(note)]
    assert any(_in_version(repo, note, version) == source for version in versions)
    copied = clipboard.copy_rows(made, [node.id], lambda _path: None)
    assert copied is not None
    back = clipboard.from_json(clipboard.to_json(copied))
    assert back is not None
    (pasted,) = clipboard.paste_nodes(
        back, note_id=note, new_id=lambda: -5, picture=lambda _node: None
    )
    backup = create_backup(tmp_path, tmp_path / "b.zip")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    stage_restore(backup, fresh)
    assert apply_pending_restore(fresh) is not None
    restored = drawn(Repository(connect(fresh / DATABASE)), note)[0].graph
    for found in (pasted.graph, restored, drawn(repo, note)[0].graph):
        assert found == source and read_drawing(found) == MADE


def _in_version(repo: Repository, note: int, version: int) -> str | None:
    repo.restore_version(version)
    return drawn(repo, note)[0].graph


def test_a_note_shows_round_dots_and_nothing_that_has_no_place(qapp: QApplication) -> None:
    def painted(diagram: Diagram) -> QImage:
        image = QImage(400, 400, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        look = GraphLook.of(DARK)
        Scene(diagram, 60, QPointF(60, 320), look.label).paint(painter, look)
        painter.end()
        return image

    sides = geo.auto_sides(MADE)
    named = tuple(replace(p, side=sides.get(p.name, p.side)) for p in MADE.points)
    free = tuple(replace(p, made=None) for p in named if not p.lost)
    drawn_now = tuple(shape for _, shape in MADE.seen())
    assert len(drawn_now) == len(MADE.shapes) - 1
    assert painted(replace(MADE, points=named)) == painted(Diagram(free, drawn_now))


def test_undo_says_diagram(repo: Repository, note: int) -> None:
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = drawn(repo, note)
    (change,) = toolbar.edit_graph(tree, node.id, ROUND)
    assert change.label == "Edit diagram"
    assert toolbar.new_graph(tree, node.id, -1, note, SHAPES).label == "Insert diagram"
    assert toolbar.new_graph(tree, node.id, -1, note, WAVE).label == "Insert graph"


def test_copied_rows_carry_it(repo: Repository, note: int) -> None:
    tree = Tree.from_forest(repo.load_tree(note))
    (node,) = drawn(repo, note)
    copied = clipboard.copy_rows(tree, [node.id], lambda _path: None)
    assert copied is not None
    text = clipboard.to_json(copied)
    back = clipboard.from_json(text)
    assert back is not None
    (pasted,) = clipboard.paste_nodes(
        back, note_id=note, new_id=lambda: -5, picture=lambda _node: None
    )
    assert pasted.graph == SHAPES and pasted.image_path is None
    data = json.loads(text)
    data["nodes"][0]["content"] = ""
    other_apps = clipboard.from_json(json.dumps(data))
    assert other_apps is not None
    assert "[Diagram: triangle ABC; side AB 3 cm;" in clipboard.plain_text(other_apps)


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
    repo.add_node(note, NodeType.IMAGE, "", graph=ROUND)
    repo.add_node(note, NodeType.IMAGE, "A wave", graph=WAVE)
    paper = GraphLook.of(_look().tokens)
    out = tmp_path / "out"
    result = export_note(repo, note, tmp_path, out, draw_graph=lambda g: drawing_png(g, paper))
    text = result.markdown.read_text(encoding="utf-8")
    links = re.findall(r"\]\((images/[^)]+)\)", text)
    assert links == [f"images/triangles-{n}.png" for n in ("diagram-1", "diagram-2", "graph-1")]
    assert "circle at O; line PQ chord" in text  # without a caption, what it draws
    image = QImage(str(out / links[0]))
    assert image.width() >= 500 and image.pixelColor(2, 2) == QColor(paper.ground)
    colours = {
        image.pixel(x, y) for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)
    }
    assert QColor(paper.lines["blue"]).rgb() in colours


def test_pdf_export_draws_it_as_lines_and_text(
    qapp: QApplication, repo: Repository, note: int, tmp_path: Path
) -> None:
    target = tmp_path / "n.pdf"
    assert not write_pdf(repo.load_tree(note), tmp_path, target, _look()).missing
    with open_pdf(target) as document:
        kinds = [item.type for item in document[0].get_objects(max_depth=10)]
        text = document[0].get_textpage().get_text_range()
    assert raw.FPDF_PAGEOBJ_IMAGE not in kinds  # never a picture: sharp at any zoom
    assert "3 cm" in text and "5 cm" in text
    assert text.index("Before") < text.index("4 cm") < text.index("scale") < text.index("After")


# Drawn


def test_a_concept_map_card_shows_it(qapp: QApplication) -> None:
    art = CardArt(Card(1, 0, 0, "", None, NodeType.IMAGE, None, SHAPES), None, QFont(), Path)
    assert 120 < art.size.width() < 300 and 90 < art.size.height() < 240


def _full() -> Diagram:
    points = tuple(
        Point(f"P{i}", (i % 10) * 1.5, (i // 10) * 1.5, f"P{i}") for i in range(geo.MAX_POINTS)
    )
    lines = tuple(
        Line(f"P{i % 60}", f"P{(i * 7 + 11) % 60}", Edge("5 cm", mark=Mark.TWO), colour="green")
        for i in range(geo.MAX_SHAPES)
        if i % 60 != (i * 7 + 11) % 60
    )
    return Diagram(points, lines)


HARD = (
    Diagram(),
    Diagram((Point("A", 0, 0),)),
    Diagram((Point("A", 999, -999, "$\\frac{a}{b}$"),)),
    Diagram((Point("A", 0, 0, "x" * 80), Point("B", 0, 0, "y" * 80)), (Line("A", "B"),)),
    Diagram(
        (Point("A", -1000, 0, "A"), Point("B", 1000, 0.001, "B")),
        (Line("A", "B", Edge("far", mark=Mark.PARALLEL_TWO), Arrow.BOTH, LineStyle.DOTTED),),
    ),
    Diagram(
        (Point("A", 0, 0, "A'"), Point("B", 3, 0), Point("C", 3, 0.01)),
        (angle("B", "A", "C", sign=Sign.THREE, label="x"), Circle("A", 1000, Fill.ONLY)),
    ),
    Diagram((Point("A", 0, 0),), (Arc("A", 0.05, 0, 360), Arc("A", 5, 350, 10))),
    _full(),
)


@pytest.mark.parametrize("diagram", HARD)
@pytest.mark.parametrize("room", [480.0, 240.0, 60.0])
def test_a_hard_one_is_drawn_and_fits(qapp: QApplication, diagram: Diagram, room: float) -> None:
    size = diagram_size(diagram, room)
    assert 0 < size.width() <= room + 1 and 0 < size.height() <= NOTE_HEIGHT + 1
    image = QImage(size.toSize(), QImage.Format.Format_RGB32)
    look = GraphLook.of(DARK)
    painter = QPainter(image)
    paint_diagram(painter, QRectF(image.rect()), diagram, look, radius=0, border=False)
    painter.end()
    ground = QColor(look.ground).rgb()
    edge = [image.pixel(x, y) for x in range(image.width()) for y in (0, image.height() - 1)]
    assert set(edge) == {ground}  # nothing runs off it


def test_it_is_as_large_as_what_is_in_it(qapp: QApplication) -> None:
    small = drawing_size(Diagram(CIRCLE.points[:2], (Line("O", "P"),)), 600)
    assert small.width() < 260 and small.height() < 120
    large = drawing_size(geo.move(TRIANGLE, ["C"], (30, 0)), 600)
    assert NOTE_WIDTH - 2 <= large.width() <= NOTE_WIDTH + 1


def test_no_name_or_label_is_on_a_line(qapp: QApplication) -> None:
    square = Diagram(
        (
            Point("A", 0, 0, "A"),
            Point("B", 3, 0, "B"),
            Point("C", 3, 3, "C"),
            Point("D", 0, 3, "D"),
        ),
        (Polygon(("A", "B", "C", "D"), (Edge("12.5 cm"),) * 4),),
    )
    slanted = Diagram(
        (Point("A", 0, 0, "A"), Point("B", 3, 2.5, "B")), (Line("A", "B", Edge("a long label")),)
    )
    for diagram in (TRIANGLE, square, slanted):
        scene = Scene(diagram, 60, QPointF(), DARK.text)
        for shape in diagram.shapes:
            if not isinstance(shape, Polygon | Line):
                continue
            sides = shape.sides() if isinstance(shape, Polygon) else ((shape.a, shape.b),)
            for a, b in sides:
                start, end = scene.points[a], scene.points[b]
                for i in range(101):
                    at = start + (end - start) * (i / 100)
                    for words in scene.words:
                        assert not words.rect.adjusted(-2, -2, 2, 2).contains(at)


def _contrast(one: QColor, other: QColor) -> float:
    def light(colour: QColor) -> float:
        parts = (colour.redF(), colour.greenF(), colour.blueF())
        r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("style", list(StyleName))
@pytest.mark.parametrize("light", [False, True])
def test_lines_and_words_are_readable_in_every_theme(style: StyleName, light: bool) -> None:
    pair = STYLES[style]
    look = GraphLook.of(pair.light if light else pair.dark)
    ground = QColor(look.ground)
    assert _contrast(QColor(look.label), ground) >= 4.5
    for name, colour in look.lines.items():
        assert _contrast(QColor(colour), ground) >= 3, name


def test_the_sides_of_words_keep_their_place(qapp: QApplication) -> None:
    for side, (x, y) in geo.DIRECTIONS.items():
        diagram = Diagram((replace(CIRCLE.points[0], side=Side8(side)),))
        (words,) = Scene(diagram, 60, QPointF(), DARK.text).words
        assert (words.at.x() > 0) - (words.at.x() < 0) == x
        assert (words.at.y() < 0) - (words.at.y() > 0) == y


def test_the_largest_one_is_drawn_quickly(qapp: QApplication) -> None:
    """A drag draws it again for every move of the mouse: 60 times a second is 16 ms."""
    diagram, look = _full(), GraphLook.of(DARK)
    image = QImage(700, 560, QImage.Format.Format_ARGB32_Premultiplied)
    times = []
    for i in range(12):
        moved = geo.move(diagram, ["P5"], (i * 0.1, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        start = time.perf_counter()
        Scene(moved, 40, QPointF(40, 500), look.label).paint(painter, look)
        times.append(time.perf_counter() - start)
        painter.end()
    print(f"drawn in {sorted(times)[6] * 1000:.1f} ms")
    assert sorted(times)[6] < 0.05  # generous: other tests may be running beside it
