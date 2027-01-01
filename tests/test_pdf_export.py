"""PDF export (task 7.13): the document built from the node tree keeps the note's look, and
the PDF written from it reads back with every row's text in note order."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import pypdfium2.raw as raw
import pytest
from PySide6.QtCore import QLocale, QMarginsF, QSizeF
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QPageSize,
    QPdfWriter,
    QTextCharFormat,
    QTextDocument,
    QTextTable,
)
from PySide6.QtWidgets import QApplication

from notes_helper.core.marks import Format, Mark
from notes_helper.core.model import NodeType, Style
from notes_helper.core.table import Table
from notes_helper.core.theme_styles import AccentName, StyleName
from notes_helper.db import Repository, connect
from notes_helper.ui.reader.pdf_export import (
    CARD_PADDING,
    EQUATION_OBJECT,
    LINE_SEPARATOR,
    PAGE_MARGIN,
    SOURCE_DPI,
    WRITER_DPI,
    PdfLook,
    build_document,
    card_boxes,
    locale_page_size,
    paper_tokens,
    pdf_path,
    print_pages,
    write_pdf,
)
from notes_helper.ui.reader.row_look import PICTURE_MISSING_TEXT
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from pdf_builder import open_pdf

EQUATION = r"E = mc^{2}"
BROKEN_EQUATION = r"\frac{a}{"


@dataclass
class Sample:
    repo: Repository
    library: Path
    note_id: int
    # Every row's text in note order (a table's cells row by row, a picture its caption).
    rows: list[str]


def _look(page: QPageSize.PageSizeId = QPageSize.PageSizeId.A4) -> PdfLook:
    load_maths_fonts()
    return PdfLook(
        tokens=paper_tokens(StyleName.DEFAULT, AccentName.OWN),
        family=QGuiApplication.font().family(),
        page=page,
        math_font=math_font_file(),
        title="Chapter 4",
    )


@pytest.fixture
def sample(qapp: QApplication, tmp_path: Path) -> Sample:
    """A note with every node type and every mark."""
    library = tmp_path / "library"
    library.mkdir()
    repo = Repository(connect(library / "library.db"))
    book = repo.create_notebook("Computer Organization")
    note = repo.create_note(book.id, "Chapter 4: Memory")
    picture = QImage(300, 120, QImage.Format.Format_RGB32)
    picture.fill(QColor("#3388cc"))
    assert picture.save(str(library / "hierarchy.png"))
    add = repo.add_node
    top = add(note.id, NodeType.CHAPTER, "Memory hierarchy")
    add(note.id, NodeType.LINE, "CS2100", parent_id=top.id)
    heading = add(note.id, NodeType.HEADING, "Caches", parent_id=top.id, style=Style(colour="blue"))
    marked = "Bold italic code x2 and highlighted words"
    line = add(
        note.id,
        NodeType.LINE,
        marked,
        parent_id=heading.id,
        marks=(
            Mark(0, 4, Format.BOLD),
            Mark(5, 11, Format.ITALIC),
            Mark(12, 16, Format.CODE),
            Mark(17, 19, Format.MATH),
            Mark(24, 35, Format.HIGHLIGHT_YELLOW),
            Mark(24, 35, Format.HIDDEN),  # a study blank: printed, never blank
        ),
    )
    add(note.id, NodeType.LINE, "Large red child", parent_id=line.id, style=Style("large", "red"))
    block = add(note.id, NodeType.BLOCK, "Locality", parent_id=heading.id)
    add(note.id, NodeType.LINE, "Temporal\nand spatial", parent_id=block.id)
    table = Table((("Level", "Size"), ("L1", "32 KB"), ("L2", "256 KB")))
    add(note.id, NodeType.TABLE, table.to_json(), parent_id=block.id)
    add(note.id, NodeType.EQUATION, EQUATION, parent_id=heading.id)
    add(note.id, NodeType.EQUATION, BROKEN_EQUATION, parent_id=heading.id)
    add(note.id, NodeType.IMAGE, "Figure 1", parent_id=top.id, image_path="hierarchy.png")
    add(note.id, NodeType.IMAGE, "Figure 2", parent_id=top.id, image_path="gone.png")
    add(note.id, NodeType.LINE, "The last line", parent_id=top.id)
    rows = [
        "Memory hierarchy",
        "CS2100",
        "Caches",
        marked,
        "Large red child",
        "Locality",
        "Temporal and spatial",
        "Level Size L1 32 KB L2 256 KB",
        EQUATION,
        BROKEN_EQUATION,
        "Figure 1",
        PICTURE_MISSING_TEXT,
        "Figure 2",
        "The last line",
    ]
    return Sample(repo, library, note.id, rows)


def _pages(path: Path) -> list[str]:
    with open_pdf(path) as document:
        return [page.get_textpage().get_text_range() for page in document]


def _words(text: str) -> list[str]:
    return text.replace(LINE_SEPARATOR, " ").split()


def _in_order(found: list[str], rows: list[str]) -> None:
    """Every row's words appear in ``found``, one row after the other. Spaces are left
    out of the comparison: the text layer Qt writes on macOS has no space between some
    words ("Section0"), though the page shows one."""
    text = "".join(found)
    at = 0
    for row in rows:
        at = text.find("".join(_words(row)), at)
        assert at >= 0, f"{row!r} is missing or out of order"
        at += len("".join(_words(row)))


def _blocks(document: QTextDocument) -> dict[str, list[tuple[str, QTextCharFormat]]]:
    """Each block's text, with the formats of its fragments."""
    found: dict[str, list[tuple[str, QTextCharFormat]]] = {}
    block = document.begin()
    while block.isValid():
        pieces = []
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            pieces.append((fragment.text(), fragment.charFormat()))
            it += 1
        found.setdefault(block.text(), pieces)
        block = block.next()
    return found


def test_the_pdf_reads_back_every_row_in_order(sample: Sample, tmp_path: Path) -> None:
    target = tmp_path / "out" / "Chapter 4 Memory.pdf"
    forest = sample.repo.load_tree(sample.note_id)
    result = write_pdf(forest, sample.library, target, _look())
    assert result.markdown == target and target.is_file()
    assert result.missing == ("gone.png",) and result.images == ()
    pages = _pages(target)
    words = [w for page in pages for w in _words(page)]
    # Typed equations are in the text too (their source, invisible over the drawing).
    _in_order(words, sample.rows)
    # Each page ends with its number in the footer.
    for number, page in enumerate(pages, start=1):
        assert _words(page)[-1] == str(number)
    assert not list(target.parent.glob(".export-*"))  # no temporary file left


def test_pictures_and_equations_are_drawn(sample: Sample, tmp_path: Path) -> None:
    target = tmp_path / "out.pdf"
    write_pdf(sample.repo.load_tree(sample.note_id), sample.library, target, _look())
    with open_pdf(target) as document:
        kinds = [obj.type for page in document for obj in page.get_objects(max_depth=15)]
    assert kinds.count(raw.FPDF_PAGEOBJ_IMAGE) == 1  # the one picture whose file is there
    assert raw.FPDF_PAGEOBJ_PATH in kinds  # the equation, drawn as shapes (and the cards)


def test_the_document_keeps_colours_sizes_and_marks(sample: Sample) -> None:
    look = _look()
    tokens = look.tokens
    document, missing = build_document(sample.repo.load_tree(sample.note_id), sample.library, look)
    assert missing == ["gone.png"]
    blocks = _blocks(document)

    def colour(text: str) -> str:
        return str(blocks[text][0][1].foreground().color().name())

    def points(text: str) -> float:
        return float(blocks[text][0][1].fontPointSize())

    assert colour("Caches") == tokens.note_blue
    assert colour("Large red child") == tokens.note_red
    assert colour("Locality") == tokens.accent  # a card's title
    assert colour("Memory hierarchy") == tokens.text
    assert points("Memory hierarchy") > points("Caches") > points("Temporal\u2028and spatial")
    assert points("Large red child") > points("Temporal\u2028and spatial")
    assert blocks["CS2100"][0][1].background().color().name() == tokens.surface_raised

    marked = dict(blocks["Bold italic code x2 and highlighted words"])
    assert marked["Bold"].fontWeight() == QFont.Weight.Bold
    assert marked["italic"].fontItalic()
    assert marked["code"].background().color().name() == tokens.surface_raised
    assert "STIX Two Text" in marked["x"].fontFamilies()
    highlighted = marked["highlighted"]
    assert highlighted.background().color().name() == tokens.highlight_yellow

    # The equation is one drawn object; LaTeX the app cannot draw is its source as code.
    objects = [
        fmt
        for pieces in blocks.values()
        for _, fmt in pieces
        if fmt.objectType() == EQUATION_OBJECT
    ]
    assert len(objects) == 1
    assert BROKEN_EQUATION in blocks
    # The table is a real table, its header row in bold.
    tables = [f for f in document.rootFrame().childFrames() for f in [f, *f.childFrames()]]
    assert any(f.format().isTableFormat() for f in tables)
    assert blocks["Level"][0][1].fontWeight() == QFont.Weight.DemiBold


@pytest.mark.parametrize(
    ("widths", "share", "total"),
    [((5.0, None), (0.13, 0.87), 100), ((5.0, 5.0), (0.5, 0.5), 25), ((60, 20), (0.75, 0.25), 100)],
)
def test_sized_table_columns_keep_their_widths(
    qapp: QApplication,
    tmp_path: Path,
    widths: tuple[float | None, ...],
    share: tuple[float, float],
    total: float,
) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Book").id, "Sizes")
    table = Table((("No.", "Notes"), ("1", "one\ntwo")), widths=widths)
    repo.add_node(note.id, NodeType.TABLE, table.to_json())
    document, _ = build_document(repo.load_tree(note.id), tmp_path, _look())
    grids = [f for f in document.rootFrame().childFrames() if isinstance(f, QTextTable)]
    look = grids[0].format().toTableFormat()
    assert look.width().rawValue() == pytest.approx(total, abs=1)
    percents = [length.rawValue() for length in look.columnWidthConstraints()]
    assert percents == pytest.approx([s * 100 for s in share], abs=1)
    write_pdf(repo.load_tree(note.id), tmp_path, tmp_path / "sizes.pdf", _look())
    _in_order(_words(_pages(tmp_path / "sizes.pdf")[0]), ["No.", "Notes", "1", "one two"])


def test_paper_is_the_light_version_of_the_style() -> None:
    light = paper_tokens(StyleName.DEFAULT, AccentName.OWN)
    assert light.name == paper_tokens(StyleName.DEFAULT, AccentName.OWN).name
    assert "light" in light.name.lower()
    dark_text = paper_tokens(StyleName.CITRUS, AccentName.OWN)
    assert "light" in dark_text.name.lower()


def test_the_page_size_follows_the_locale(sample: Sample, tmp_path: Path) -> None:
    us = QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)
    germany = QLocale(QLocale.Language.German, QLocale.Country.Germany)
    assert locale_page_size(us) is QPageSize.PageSizeId.Letter
    assert locale_page_size(germany) is QPageSize.PageSizeId.A4
    forest = sample.repo.load_tree(sample.note_id)
    for page, width in ((QPageSize.PageSizeId.Letter, 612), (QPageSize.PageSizeId.A4, 595)):
        target = tmp_path / f"{page.name}.pdf"
        write_pdf(forest, sample.library, target, _look(page))
        with open_pdf(target) as document:
            assert round(document[0].get_width()) == width


def test_a_pdf_name_is_made_safe(tmp_path: Path) -> None:
    assert pdf_path(tmp_path, "Memory: week 4?.pdf") == tmp_path / "Memory week 4.pdf"
    assert pdf_path(tmp_path, "  ") == tmp_path / "Untitled.pdf"


def test_a_failed_write_leaves_no_file(sample: Sample, tmp_path: Path) -> None:
    blocker = tmp_path / "a file"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(OSError):
        write_pdf(sample.repo.load_tree(sample.note_id), sample.library, blocker / "x.pdf", _look())


def test_a_large_note_exports_in_reasonable_time(qapp: QApplication, tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Book").id, "Long")
    top = repo.add_node(note.id, NodeType.CHAPTER, "Long lecture")
    rows = ["Long lecture"]
    for n in range(50):
        heading = repo.add_node(note.id, NodeType.HEADING, f"Section {n}", parent_id=top.id)
        rows.append(f"Section {n}")
        for m in range(9):
            text = f"Point {n}.{m} with enough words to wrap now and then across the page"
            repo.add_node(note.id, NodeType.LINE, text, parent_id=heading.id)
            rows.append(text)
    assert len(rows) > 500
    target = tmp_path / "long.pdf"
    start = time.perf_counter()
    write_pdf(repo.load_tree(note.id), tmp_path, target, _look())
    assert time.perf_counter() - start < 20.0
    pages = _pages(target)
    assert len(pages) > 5
    _in_order([w for page in pages for w in _words(page)], rows)


def test_a_card_split_by_a_page_break_stays_on_each_page(
    qapp: QApplication, tmp_path: Path
) -> None:
    """A picture's card that runs onto the next page is drawn as one box on each page, each around
    its own lines and inside the page: never tinting the margins or the gap between pages."""
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Book").id, "Trip")
    top = repo.add_node(note.id, NodeType.CHAPTER, "Working backward")
    for n in range(14):
        repo.add_node(note.id, NodeType.LINE, f"Intro {n}", parent_id=top.id)
    picture = repo.add_node(note.id, NodeType.IMAGE, "Planning a trip", parent_id=top.id)
    for n in range(30):
        repo.add_node(note.id, NodeType.LINE, f"Step {n}", parent_id=picture.id)
    look = _look()
    document, _ = build_document(repo.load_tree(note.id), tmp_path, look)
    writer = QPdfWriter(str(tmp_path / "trip.pdf"))
    writer.setResolution(WRITER_DPI)
    writer.setPageSize(QPageSize(look.page))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    print_pages(document, writer, look.tokens)
    scale = WRITER_DPI / SOURCE_DPI
    boxes = card_boxes(document, scale)
    assert [page for page, _ in boxes] == [0, 1]
    height = document.pageSize().height()
    margin = PAGE_MARGIN * scale
    pad = 2 * CARD_PADDING * scale
    for page, box in boxes:
        assert box.top() >= page * height + margin - pad
        assert box.bottom() <= (page + 1) * height - margin + pad
    del writer


def test_a_plain_block_has_no_box_and_lines_up_with_the_headings(
    qapp: QApplication, tmp_path: Path
) -> None:
    """As on the screen (task 9.30): only a picture or a callout is a box, and what is in a
    plain block has the whole width of the page."""
    wide = QImage(2000, 100, QImage.Format.Format_RGB32)
    wide.fill(QColor("white"))
    assert wide.save(str(tmp_path / "wide.png"))
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Book").id, "Trip")
    top = repo.add_node(note.id, NodeType.HEADING, "Heading")
    block = repo.add_node(note.id, NodeType.BLOCK, "Block", parent_id=top.id)
    for parent in (block, top):
        repo.add_node(note.id, NodeType.IMAGE, "", parent_id=parent.id, image_path="wide.png")
    look = _look()
    document, _ = build_document(repo.load_tree(note.id), tmp_path, look)
    document.setPageSize(QSizeF(look.content_width + 2 * PAGE_MARGIN, 1100))
    assert len(card_boxes(document, 1)) == 1  # the picture on the page
    layout = document.documentLayout()
    lefts, widths = {}, []
    at = document.begin()
    while at.isValid():
        lefts[at.text()] = layout.blockBoundingRect(at).left()
        found = at.begin()
        while not found.atEnd():
            look_of = found.fragment().charFormat()
            if look_of.isImageFormat():
                widths.append(look_of.toImageFormat().width())
            found += 1
        at = at.next()
    assert lefts["Block"] == lefts["Heading"]
    assert widths == pytest.approx([look.content_width, look.content_width - 26])
