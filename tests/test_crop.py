"""The crop tool's reading and placing (task 8.2), without Qt: the text in a box, its
picture, and where either goes in the note.

Edge cases: an empty box, a box over a picture only, hidden text (invisible or under a
picture on top), a box cutting through characters, text and a picture together, a tiny
box or one off the page, a whole page (the picture's size is capped), a rotated page, two
columns (read by position), and no row picked (the end of the note or hoisted node).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from notes_helper.core.crop import PICTURE_LABEL, TEXT_LABEL, cropped_lines, cropped_picture
from notes_helper.core.history import InsertTree
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.tree import Tree
from notes_helper.importer.crop import (
    CROP_SCALE,
    MAX_SIDE_PX,
    clip_box,
    crop_lines,
    crop_png,
    crop_scale,
)
from pdf_builder import PageSpec, Png, build_ligature_pdf, build_pdf, read_png


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    """Page 1: two columns of text; a picture with nothing on it; text drawn invisibly;
    text under a picture drawn on top; a picture with a caption beside it. Page 2: the
    same page turned a quarter (``/Rotate`` 90) with one word. Page 3: a blank page."""
    page = (
        PageSpec()
        .text("Left one", 40, 100)
        .text("Right one", 320, 100)
        .text("Left two", 40, 130)
        .text("Right two", 320, 130)
        .image(40, 200, 200, 100, (20, 20), (0, 120, 200), False)
        .text("Ghost text", 40, 350, mode=3)
        .text("Under a picture", 320, 350)
        .image(310, 340, 200, 40, (20, 20), (200, 0, 0), False)
        .image(40, 450, 120, 80, (20, 20), (0, 160, 0), False)
        .text("Caption", 200, 480)
    )
    turned = PageSpec(300, 400, rotation=90).text("Turned", 40, 60)
    return build_pdf(tmp_path / "crop.pdf", [page, turned, PageSpec()])


# Reading the text in a box


def test_a_box_over_two_columns_reads_by_position(pdf: Path) -> None:
    assert crop_lines(pdf, 1, (0, 80, 600, 150)) == [
        "Left one",
        "Left two",
        "Right one",
        "Right two",
    ]


def test_an_empty_box_and_a_picture_alone_have_no_text(pdf: Path) -> None:
    assert crop_lines(pdf, 3, (0, 0, 600, 800)) == []  # a blank page
    assert crop_lines(pdf, 1, (30, 190, 250, 310)) == []  # a picture, nothing on it


def test_hidden_text_counts_as_no_text(pdf: Path) -> None:
    assert crop_lines(pdf, 1, (30, 330, 300, 370)) == []  # drawn invisibly
    assert crop_lines(pdf, 1, (300, 330, 560, 390)) == []  # under a picture on top


def test_a_box_cutting_through_characters_keeps_those_whose_centre_is_inside(
    pdf: Path,
) -> None:
    # "Left one" runs from about x 40 to 83: a box ending at 70 cuts it after "Left o".
    assert crop_lines(pdf, 1, (40, 95, 70, 120)) == ["Left o"]


def test_a_word_with_a_ligature_is_read_whole(tmp_path: Path) -> None:
    pdf = build_ligature_pdf(tmp_path / "lig.pdf", [("two coe\ufb03cients di\ufb00er", 50, 100, 0)])
    assert crop_lines(pdf, 1, (40, 70, 500, 120)) == ["two coefficients differ"]


def test_text_and_a_picture_together_give_only_the_text(pdf: Path) -> None:
    assert crop_lines(pdf, 1, (30, 440, 300, 540)) == ["Caption"]


def test_a_rotated_page_maps_the_box_through_the_rotation(pdf: Path) -> None:
    # Page 2 is 300 x 400 turned to 400 x 300: "Turned" now runs down, near the right.
    assert crop_lines(pdf, 2, (320, 30, 350, 90)) == ["Turned"]
    assert crop_lines(pdf, 2, (30, 40, 100, 80)) == []  # where it was before turning
    png = crop_png(pdf, 2, (320, 30, 350, 90))
    assert png is not None
    picture = _png(png, pdf.parent / "turned.png")
    assert (picture.width, picture.height) == (90, 180)  # 30 x 60 points at 3x
    assert _has_dark(picture)  # the word is in the picture, not white page


def test_a_box_off_the_page_is_clipped_to_it(pdf: Path) -> None:
    assert crop_lines(pdf, 1, (-100, 80, 200, 150)) == ["Left one", "Left two"]
    assert clip_box((-10, -10, 50, 60), 40, 40) == (0.0, 0.0, 40, 40)
    assert clip_box((50, 60, 10, 20), 100, 100) == (10, 20, 50, 60)  # corners any order
    assert clip_box((500, 500, 600, 600), 100, 100) is None  # off the page
    assert clip_box((10, 10, 10.5, 50), 100, 100) is None  # thinner than a point
    assert crop_lines(pdf, 1, (700, 900, 800, 1000)) == []
    assert crop_png(pdf, 1, (700, 900, 800, 1000)) is None
    assert crop_lines(pdf, 9, (0, 0, 100, 100)) == [] and crop_png(pdf, 9, (0, 0, 9, 9)) is None


# The picture of a box


def test_a_cropped_picture_is_sharp(pdf: Path) -> None:
    png = crop_png(pdf, 1, (40, 200, 240, 300))  # the blue picture, 200 x 100 points
    assert png is not None
    picture = _png(png, pdf.parent / "blue.png")
    assert (picture.width, picture.height) == (200 * CROP_SCALE, 100 * CROP_SCALE)
    r, _g, b = picture.pixel(picture.width // 2, picture.height // 2)[:3]
    assert b > 150 and r < 60  # the picture itself, drawn into the PNG


def test_a_whole_page_picture_is_capped(pdf: Path) -> None:
    png = crop_png(pdf, 1, (0, 0, 600, 800))
    assert png is not None
    picture = _png(png, pdf.parent / "page.png")
    assert max(picture.width, picture.height) <= MAX_SIDE_PX
    assert picture.height == MAX_SIDE_PX and picture.width == 1536
    assert crop_scale((0, 0, 100, 100)) == CROP_SCALE
    assert crop_scale((0, 0, 600, 2000)) == pytest.approx(MAX_SIDE_PX / 2000)


def _png(data: bytes, path: Path) -> Png:
    path.write_bytes(data)
    return read_png(path)


def _has_dark(picture: Png) -> bool:
    return any(
        sum(picture.pixel(x, y)[:3]) < 200
        for x in range(0, picture.width, 3)
        for y in range(0, picture.height, 3)
    )


# Where the crop goes in the note


def _node(node_id: int, kind: NodeType, parent: int | None, position: int) -> Node:
    return Node(node_id, 1, parent, position, kind, f"n{node_id}", Style(), 1, None)


def _tree() -> Tree:
    """1 chapter > (2 block > 3 line), 4 line."""
    return Tree(
        [
            _node(1, NodeType.CHAPTER, None, 0),
            _node(2, NodeType.BLOCK, 1, 0),
            _node(3, NodeType.LINE, 2, 0),
            _node(4, NodeType.LINE, 1, 1),
        ]
    )


def test_cropped_lines_go_after_the_row_with_their_page() -> None:
    tree = _tree()
    ids = iter(range(-1, -10, -1))
    command = cropped_lines(tree, 3, ["one", "  ", "two "], 7, 1, lambda: next(ids))
    assert isinstance(command, InsertTree) and command.label == TEXT_LABEL
    after = command.apply(tree)
    assert [n.id for n in after.children(2)] == [3, -1, -2]
    assert [(after[i].type, after[i].content, after[i].source_page) for i in (-1, -2)] == [
        (NodeType.LINE, "one", 7),
        (NodeType.LINE, "two", 7),
    ]


def test_no_text_inserts_nothing() -> None:
    assert cropped_lines(_tree(), 3, ["", "  "], 1, 1, lambda: -1) is None
    assert cropped_lines(_tree(), 3, [], 1, 1, lambda: -1) is None


def test_a_cropped_picture_goes_where_a_pasted_one_does_with_its_page() -> None:
    tree = _tree()
    command = cropped_picture(tree, 4, -1, "notes/1/images/p.png", 3, 1)
    assert command.label == PICTURE_LABEL
    after = command.apply(tree)
    assert [n.id for n in after.children(1)] == [2, 4, -1]  # after a plain line
    node = after[-1]
    assert (node.type, node.source_page, node.image_path) == (
        NodeType.IMAGE,
        3,
        "notes/1/images/p.png",
    )
    inside = cropped_picture(tree, 2, -1, "p.png", 3, 1).apply(tree)
    assert [n.id for n in inside.children(2)] == [3, -1]  # a block takes it last (6.13)


def test_with_no_row_the_crop_goes_at_the_end_of_the_note_or_hoisted_node() -> None:
    tree = _tree()
    after = cropped_picture(tree, None, -1, "p.png", 2, 1).apply(tree)
    assert [n.id for n in after.children(None)] == [1, -1]
    hoisted = cropped_lines(tree, None, ["x"], 2, 1, lambda: -1, hoist=2)
    assert hoisted is not None
    assert [n.id for n in hoisted.apply(tree).children(2)] == [3, -1]
    gone = cropped_lines(tree, 99, ["x"], 2, 1, lambda: -1)  # a row no longer there
    assert gone is not None and [n.id for n in gone.apply(tree).children(None)] == [1, -1]
