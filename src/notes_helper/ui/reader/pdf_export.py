"""Writing a note to a PDF that looks like the note (task 7.13).

Markdown export drops colour and size; this keeps them. The document is built from the
node tree (the source of truth), never from Markdown: a ``QTextDocument`` with one block per
row, laid out as the reader lays rows out (``note_view``'s plan: blocks and pictures on the
page open a card; lines indent their children), and printed with ``QPdfWriter``.

Kept: node types and indentation, text size and colour, bold, italic, code and formulas
(6.4, 7.23), highlights (6.16), tables (6.9), pictures with their captions, the note font
(6.11), typed equations (7.24) and callouts (8.13). Study mode's hidden highlights (6.17) are
printed as plain highlights: a blank is never exported blank. Graphs (8.10) and charts (9.21)
are drawn as lines and text.

Colours are the Light version of the student's style, for paper (``paper_tokens``). The page
size follows the system locale (Letter where inches are used, else A4), with 2 cm margins
and the page number in each footer. ``print_pages`` paints the pages, not
``QTextDocument.print_``: that fills a card's background as one box, so a card split by a
page break would tint the margins and the gap between the pages. Each page gets its own
part of the card instead (``card_boxes``).

Everything here uses Qt GUI classes only (no widgets), so ``write_pdf`` runs on a worker
thread: a long note never freezes the window. PySide holds Python's lock for the length of
each Qt call, so the layout is done a few blocks per call and the pages one per call. Load
the tree, the tokens and the fonts on the UI thread first (``PdfLook``), then hand them
over.

Lengths are in the reader's pixels (96 per inch); the layout scales them to the writer's
resolution. Fonts are set in points (``px * 0.75``), since a pixel size would be
taken as the writer's own, much smaller, pixels. A typed equation is a custom text object
(``EquationObject``) painted from its SVG by ``QSvgRenderer``, so it stays sharp; its LaTeX
source is written over it in almost transparent text (Qt leaves fully transparent text
out of the file), so the PDF's text holds it for search and copying.
"""

from __future__ import annotations

import os
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from PySide6.QtCore import QByteArray, QLocale, QMarginsF, QPointF, QRect, QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPalette,
    QPdfWriter,
    QPen,
    QPyTextObject,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextFrame,
    QTextFrameFormat,
    QTextImageFormat,
    QTextLength,
    QTextTableFormat,
)
from PySide6.QtSvg import QSvgRenderer

from notes_helper.core.callout import Callout, callout_of, tone
from notes_helper.core.drawing import read_drawing
from notes_helper.core.equation import render
from notes_helper.core.languages import LanguageFonts
from notes_helper.core.marks import Format, Marks, highlight_of, runs, without_links
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.pill import shows_as_pill
from notes_helper.core.table import Table
from notes_helper.core.theme_styles import AccentName, resolve
from notes_helper.core.toolbar import size_scale
from notes_helper.db.export import ExportResult, file_stem
from notes_helper.ui.callouts import CALLOUT_ICONS, ICON_SIZE, paint_box
from notes_helper.ui.chart.drawing import drawing_size, paint_drawing
from notes_helper.ui.graph.painter import GraphLook
from notes_helper.ui.icons import svg
from notes_helper.ui.note_font import NoteFonts
from notes_helper.ui.reader.node_row import (
    CALLOUT_SPACE,
    IMAGE_MAX_HEIGHT,
    INDENT_STEP,
    LEADING,
    PICTURE_MISSING_TEXT,
    ROW_LOOK,
    RowKind,
    note_colour,
)
from notes_helper.ui.text_formats import code_family, formatted_pieces
from notes_helper.ui.theme import ThemeTokens

PDF_SUFFIX: Final = ".pdf"
SOURCE_DPI: Final = 96.0  # the reader's pixels, which every length here is in
POINTS_PER_PX: Final = 0.75
WRITER_DPI: Final = 1200  # finer than this gains nothing; coarser breaks words in the text
INDENT_SCALE: Final = WRITER_DPI / SOURCE_DPI
CARD_PADDING: Final = 12.0
CARD_GAP: Final = 12.0
CARD_BORDER: Final = 1.0
CELL_PADDING: Final = 6.0
IMAGE_GAP: Final = 4.0  # between a picture and its caption
EQUATION_PAD: Final = 4.0  # how far a highlight reaches around an equation
PAGE_NUMBER_SCALE: Final = 0.75  # the footer's page number, times the text size
LINE_SEPARATOR: Final = "\u2028"  # a line break inside one row (``\n`` would start a block)
# Almost transparent: Qt leaves text with no opacity at all out of the PDF.
HIDDEN_ALPHA: Final = 1

EQUATION_OBJECT: Final = int(QTextFormat.ObjectTypes.UserObject) + 13
GRAPH_OBJECT: Final = EQUATION_OBJECT + 1
SVG_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 130
SOURCE_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 131
BACK_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 132
PAPER_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 133
CARD_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 134  # on a card's frame
GRAPH_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 135  # its source
ROOM_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 136  # the width it has
CALLOUT_PROPERTY: Final = int(QTextFormat.Property.UserProperty) + 137  # on a callout's frame
CALLOUT_GAP: Final = 6.0  # above and below a callout inside a card
PAGE_MARGIN: Final = 2 / 2.54 * SOURCE_DPI  # 2 cm, in px
CARD_RADIUS: Final = 12.0
LAYOUT_STEP: Final = 25  # blocks laid out per Qt call (``lay_out_in_steps``)


def paper_tokens(style: str, accent: AccentName) -> ThemeTokens:
    """The Light version of ``style`` with ``accent``: the colours a note is printed in."""
    return resolve(style, accent, light=True)


def locale_page_size(locale: QLocale | None = None) -> QPageSize.PageSizeId:
    """Letter where the locale measures in inches (the US), else A4."""
    system = (locale or QLocale.system()).measurementSystem()
    if system == QLocale.MeasurementSystem.ImperialUSSystem:
        return QPageSize.PageSizeId.Letter
    return QPageSize.PageSizeId.A4


def pdf_path(folder: Path, name: str) -> Path:
    """Where a PDF export named ``name`` goes: made safe as Markdown's name, plus ``.pdf``."""
    stem = name[: -len(PDF_SUFFIX)] if name.lower().endswith(PDF_SUFFIX) else name
    return folder / (file_stem(stem) + PDF_SUFFIX)


@dataclass(frozen=True)
class PdfLook:
    """What the PDF looks like, read on the UI thread: colours, the reader's text size and
    line spacing, the note font (resolved to an installed family) and the page size."""

    tokens: ThemeTokens
    family: str  # the note font, or the app's own
    languages: LanguageFonts = ()  # fonts for other languages (task 9.7), installed
    text_size: int = 16  # px, the reader's Text size setting
    leading: float = LEADING
    page: QPageSize.PageSizeId = QPageSize.PageSizeId.A4
    math_font: str | None = None  # the STIX Two Math file, for equations
    title: str = ""  # the PDF's title, shown by viewers

    @property
    def fonts(self) -> NoteFonts:
        return NoteFonts(self.family, self.languages)

    @property
    def content_width(self) -> float:
        """The text's width on the page, in px: the page less its 2 cm margins."""
        width_mm = QPageSize(self.page).size(QPageSize.Unit.Millimeter).width()
        return width_mm / 25.4 * SOURCE_DPI - 2 * PAGE_MARGIN


def device_scale(document: QTextDocument) -> float:
    """The writer's pixels to one of the reader's."""
    device = document.documentLayout().paintDevice()
    return device.logicalDpiY() / SOURCE_DPI if device is not None else 1.0


class EquationObject(QPyTextObject):
    """Draws a typed equation's SVG into the document, at its own size, so the PDF holds
    it as lines and shapes, with its source as near-invisible text over it."""

    def intrinsicSize(  # noqa: N802 (Qt's name)
        self, doc: QTextDocument, pos_in_document: int, format: QTextFormat
    ) -> QSizeF:
        renderer = QSvgRenderer(QByteArray(format.property(SVG_PROPERTY)))
        return QSizeF(renderer.defaultSize()) * device_scale(doc)

    def drawObject(  # noqa: N802 (Qt's name)
        self,
        painter: QPainter,
        rect: QRectF | QRect,
        doc: QTextDocument,
        pos_in_document: int,
        format: QTextFormat,
    ) -> None:
        rect = QRectF(rect)
        painter.save()
        try:
            back = format.property(BACK_PROPERTY)
            if isinstance(back, str) and back:
                pad = EQUATION_PAD * device_scale(doc)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(back))
                painter.drawRoundedRect(rect.adjusted(-pad, -pad / 2, pad, pad / 2), pad, pad)
            QSvgRenderer(QByteArray(format.property(SVG_PROPERTY))).render(painter, rect)
            source = format.property(SOURCE_PROPERTY)
            if isinstance(source, str) and source:
                _hidden_text(painter, rect, source, str(format.property(PAPER_PROPERTY)))
        finally:
            painter.restore()


class GraphObject(QPyTextObject):
    """Draws a graph (task 8.10), a chart (task 9.21) or a diagram (task 9.25) into the document
    from its source, as lines and text, so it is sharp at any zoom."""

    def __init__(self, look: GraphLook, parent: QTextDocument) -> None:
        super().__init__(parent)
        self._look = look

    def intrinsicSize(  # noqa: N802 (Qt's name)
        self, doc: QTextDocument, pos_in_document: int, format: QTextFormat
    ) -> QSizeF:
        room = float(format.property(ROOM_PROPERTY))
        drawing = read_drawing(str(format.property(GRAPH_PROPERTY)))
        return drawing_size(drawing, room) * device_scale(doc)

    def drawObject(  # noqa: N802 (Qt's name)
        self,
        painter: QPainter,
        rect: QRectF | QRect,
        doc: QTextDocument,
        pos_in_document: int,
        format: QTextFormat,
    ) -> None:
        rect, scale = QRectF(rect), device_scale(doc)
        drawing = read_drawing(str(format.property(GRAPH_PROPERTY)))
        painter.save()
        try:
            painter.translate(rect.topLeft())
            painter.scale(scale, scale)
            place = QRectF(0, 0, rect.width() / scale, rect.height() / scale)
            paint_drawing(painter, place, drawing, self._look, doc.defaultFont())
        finally:
            painter.restore()


def _hidden_text(painter: QPainter, rect: QRectF, text: str, paper: str) -> None:
    """``text`` on one line across ``rect``, in the paper's colour and almost transparent:
    found by search and copying, never seen."""
    font = QFont(code_family())
    font.setPixelSize(100)
    width = QFontMetricsF(font, painter.device()).horizontalAdvance(text)
    size = max(min(100 * rect.width() / max(width, 1.0), rect.height()), 1.0)
    font.setPixelSize(max(round(size), 1))
    colour = QColor(paper)
    colour.setAlpha(HIDDEN_ALPHA)
    painter.setFont(font)
    painter.setPen(QPen(colour))
    painter.drawText(rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)


@dataclass
class _Builder:
    look: PdfLook
    library_dir: Path
    document: QTextDocument = field(default_factory=QTextDocument)
    missing: list[str] = field(default_factory=list)
    _in_callout: bool = False  # what is written now is inside a callout (task 8.13)
    _inset: float = 0.0  # the width a callout inside a card takes for its own edges
    _fresh: bool = True  # the cursor's block is empty and unused: write into it

    def __post_init__(self) -> None:
        # The page margins, set first: setting them on a built document lays all of it
        # out in one Qt call (see ``lay_out_in_steps``).
        root = self.document.rootFrame().frameFormat()
        root.setMargin(PAGE_MARGIN)
        root.setPadding(0)
        root.setBorder(0)
        self.document.rootFrame().setFrameFormat(root)
        font = QFont(self.look.family)
        font.setPointSizeF(self.look.text_size * PAGE_NUMBER_SCALE * POINTS_PER_PX)
        self.document.setDefaultFont(font)  # the page numbers' font
        self._equations = EquationObject(self.document)
        self.document.documentLayout().registerHandler(EQUATION_OBJECT, self._equations)
        self._graphs = GraphObject(GraphLook.of(self.look.tokens), self.document)
        self.document.documentLayout().registerHandler(GRAPH_OBJECT, self._graphs)
        self.cursor = QTextCursor(self.document)

    # Layout: the reader's plan (``NoteView._plan``)

    def add(self, forest: Sequence[TreeNode]) -> None:
        for top in forest:
            self._node(top, None, None, 0)
        self._shrink_last()

    def _shrink_last(self) -> None:
        """Take the height off the empty block Qt keeps after a last card or table."""
        if not self._fresh:
            return
        last = QTextBlockFormat()
        last.setLineHeight(0, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
        self.cursor.setBlockFormat(last)
        tiny = QTextCharFormat()
        tiny.setFontPointSize(1)
        self.cursor.setBlockCharFormat(tiny)

    def _callout(self, item: TreeNode, preset: Callout, card: QTextFrame | None, left: int) -> None:
        """A callout with everything under it: a card of its own, or a box in ``card``."""
        container = self.document.rootFrame() if card is None else card
        line = item.node.type is NodeType.LINE
        frame = self._open_card(preset, inside=card is not None, left=left)
        self._in_callout = True
        self._inset = left + 2 * (CARD_PADDING + CARD_BORDER) if card is not None else 0.0
        self._row(item, RowKind.LINE if line else RowKind.BLOCK_TITLE, CALLOUT_SPACE)
        # As the reader does: under a block's own title at its level, else a step in.
        step = INDENT_STEP if line or card is not None else 0
        for child in item.children:
            self._node(child, item, frame, CALLOUT_SPACE + step)
        self._shrink_last()
        self._in_callout, self._inset = False, 0.0
        self._close(container)

    def _node(
        self, item: TreeNode, parent: TreeNode | None, card: QTextFrame | None, indent: int
    ) -> None:
        kind = item.node.type
        preset = None if self._in_callout else callout_of(item.node)
        if preset is not None:
            self._callout(item, preset, card, indent if card is not None else 0)
            return
        if card is None and kind in (NodeType.BLOCK, NodeType.IMAGE):
            frame = self._open_card()
            self._row(item, RowKind.BLOCK_TITLE, 0)
            for child in item.children:
                self._node(child, item, frame, 0)
            self._shrink_last()
            self._close(self.document.rootFrame())
            return
        if card is not None:
            if kind is NodeType.LINE:
                row_kind = RowKind.CHIP if _is_pill(item, parent) else RowKind.LINE
            else:
                row_kind = RowKind.BLOCK_TITLE
            self._row(item, row_kind, indent)
            for child in item.children:
                self._node(child, item, card, indent + INDENT_STEP)
            return
        if kind is NodeType.CHAPTER:
            row_kind = RowKind.CHAPTER
        elif kind is NodeType.HEADING:
            row_kind = RowKind.HEADING
        elif _is_pill(item, parent):
            row_kind = RowKind.CHIP
        else:
            row_kind = RowKind.LINE
        self._row(item, row_kind, indent)
        step = INDENT_STEP if kind is NodeType.LINE else 0
        for child in item.children:
            self._node(child, item, None, indent + step)

    def _open_card(
        self, preset: Callout | None = None, *, inside: bool = False, left: int = 0
    ) -> QTextFrame:
        """Start a card, or a callout's box: ``inside`` a card, from ``left``."""
        # No background or border here: Qt fills a frame's background as one box, across
        # the gap between pages too. ``paint_boxes`` draws each page's part of the card.
        frame = QTextFrameFormat()
        frame.setProperty(CARD_PROPERTY, True)
        if preset is not None:
            frame.setProperty(CALLOUT_PROPERTY, preset.value)
        frame.setLeftMargin(left)
        frame.setPadding(CARD_PADDING + CARD_BORDER)
        gap = CALLOUT_GAP if inside else CARD_GAP / 2
        frame.setTopMargin(gap)
        frame.setBottomMargin(gap)
        made = self.cursor.insertFrame(frame)
        self._fresh = True
        return made

    def _close(self, container: QTextFrame) -> None:
        """Go on after a card or table, in ``container``."""
        self.cursor = container.lastCursorPosition()
        self._fresh = True

    def _container(self) -> QTextFrame:
        return self.cursor.currentFrame()

    def _block(
        self,
        top: float,
        bottom: float,
        indent: int,
        *,
        centre: bool = False,
        spaced: bool = True,
    ) -> None:
        """Start a row's block (``spaced``: with the reader's line spacing; a picture has
        none)."""
        look = QTextBlockFormat()
        look.setTopMargin(top)
        look.setBottomMargin(bottom)
        # Qt scales the other lengths to the printer, but not a block's indent.
        look.setLeftMargin(indent * INDENT_SCALE)
        if spaced:
            look.setLineHeight(
                100.0 * (1.0 + self.look.leading),
                QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
            )
        if centre:
            look.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        if self._fresh:
            self.cursor.setBlockFormat(look)
            self.cursor.setBlockCharFormat(QTextCharFormat())
        else:
            self.cursor.insertBlock(look, QTextCharFormat())
        self._fresh = False

    # Rows

    def _base(self, item: TreeNode, kind: RowKind) -> QTextCharFormat:
        """The row's own look: font, size and colour, as ``NodeRow`` draws them."""
        tokens = self.look.tokens
        node = item.node
        scale, weight, _, _ = ROW_LOOK[kind]
        px = max(round(self.look.text_size * scale * size_scale(node.style.size)), 8)
        look = QTextCharFormat()
        look.setFontFamilies(self.look.fonts.families(()))
        look.setFontPointSize(px * POINTS_PER_PX)
        look.setFontWeight(weight)
        colour = note_colour(tokens, node.style.colour)
        if colour is None:
            title = kind is RowKind.BLOCK_TITLE and node.type is not NodeType.IMAGE
            if title and not self._in_callout:
                colour = tokens.accent
            elif kind in (RowKind.CHIP, RowKind.IMAGE) or node.type is NodeType.IMAGE:
                colour = tokens.text_muted
            else:
                colour = tokens.text
        look.setForeground(QColor(colour))
        if kind is RowKind.CHIP:
            look.setBackground(QColor(tokens.surface_raised))
        return look

    def _row(self, item: TreeNode, kind: RowKind, indent: int) -> None:
        node = item.node
        if node.type is NodeType.IMAGE:
            self._picture(item, indent)
        elif node.type is NodeType.TABLE:
            self._table(item, indent)
        elif node.type is NodeType.EQUATION:
            self._equation(item, indent)
        else:
            _, _, top, bottom = ROW_LOOK[kind]
            self._block(top, bottom, indent)
            self._text(node.content, node.marks, self._base(item, kind))

    def _text(self, text: str, marks: Marks, base: QTextCharFormat) -> None:
        """``text`` with its marks over ``base``. Study blanks (``hidden``) print as the
        highlight they are, and a link as plain text (task 9.9)."""
        tokens = self.look.tokens
        for part, formats in runs(text, without_links(marks)):
            shown = formats - {Format.HIDDEN}
            if not shown:
                self._plain(self.cursor, part, base, text)
                continue
            for start, end, mark in formatted_pieces(part, shown, tint=False, tokens=tokens):
                look = QTextCharFormat(base)
                look.merge(mark)
                piece = part[start:end]
                if shown & {Format.CODE, Format.MATH}:  # these keep their own font
                    self.cursor.insertText(piece.replace("\n", LINE_SEPARATOR), look)
                else:
                    self._plain(self.cursor, piece, look, text)

    def _plain(self, cursor: QTextCursor, part: str, look: QTextCharFormat, whole: str) -> None:
        """``part`` of the row's text ``whole`` in ``look``, each language in its font."""
        part = part.replace("\n", LINE_SEPARATOR)
        at = 0
        for start, end, font in self.look.fonts.stretches(part, whole):
            if at < start:
                cursor.insertText(part[at:start], look)
            own = QTextCharFormat(look)
            own.setFontFamilies([font])
            cursor.insertText(part[start:end], own)
            at = end
        if at < len(part):
            cursor.insertText(part[at:], look)

    def _picture(self, item: TreeNode, indent: int) -> None:
        node = item.node
        _, _, top, bottom = ROW_LOOK[RowKind.IMAGE]
        base = self._base(item, RowKind.IMAGE)
        room = self.look.content_width - self._inset - indent - 2 * (CARD_PADDING + CARD_BORDER)
        if node.graph is not None:
            self._block(top, IMAGE_GAP if node.content else bottom, indent, spaced=False)
            graph = QTextCharFormat()
            graph.setObjectType(GRAPH_OBJECT)
            graph.setProperty(GRAPH_PROPERTY, node.graph)
            graph.setProperty(ROOM_PROPERTY, room)
            self.cursor.insertText("\ufffc", graph)
            if node.content:
                self._block(0, bottom, indent)
                self._text(node.content, (), base)
            return
        image = QImage()
        if node.image_path is not None:
            image = QImage(str(self.library_dir / Path(node.image_path)))
        self._block(top, IMAGE_GAP if node.content else bottom, indent, spaced=image.isNull())
        if image.isNull():
            if node.image_path is not None:
                self.missing.append(node.image_path)
            self.cursor.insertText(PICTURE_MISSING_TEXT, base)
        else:
            name = f"picture-{node.id}"
            self.document.addResource(
                int(QTextDocument.ResourceType.ImageResource), QUrl(name), image
            )
            scale = min(1.0, room / image.width(), IMAGE_MAX_HEIGHT / image.height())
            picture = QTextImageFormat()
            picture.setName(name)
            picture.setWidth(max(image.width() * scale, 1.0))
            picture.setHeight(max(image.height() * scale, 1.0))
            self.cursor.insertImage(picture)
        if node.content:
            self._block(0, bottom, indent)
            self._text(node.content, (), base)

    def _table(self, item: TreeNode, indent: int) -> None:
        tokens = self.look.tokens
        table = Table.from_json(item.node.content)
        _, _, top, bottom = ROW_LOOK[RowKind.LINE]
        container = self._container()
        if not self._fresh:
            self._block(0, 0, indent)  # a table goes after the row before it, not inside
        look = QTextTableFormat()
        look.setBorder(1.0)
        look.setBorderBrush(QBrush(QColor(tokens.border)))
        look.setBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        look.setBorderCollapse(True)
        look.setCellSpacing(0)
        look.setCellPadding(CELL_PADDING)
        look.setTopMargin(top + 4)
        look.setBottomMargin(bottom + 4)
        look.setLeftMargin(indent)
        look.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100))
        if table.sized:  # the student's widths, all narrower if they do not fit the page
            room = self.look.content_width - self._inset - indent
            room = max(room - 2 * (CARD_PADDING + CARD_BORDER), 1.0)
            widths = table.column_widths(room, self.look.text_size)
            total = sum(widths)
            percent = QTextLength.Type.PercentageLength
            look.setWidth(QTextLength(percent, min(total / room, 1.0) * 100))
            look.setColumnWidthConstraints([QTextLength(percent, w / total * 100) for w in widths])
        if table.header:
            look.setHeaderRowCount(1)  # repeated at the top of each page it runs onto
        grid = self.cursor.insertTable(table.row_count, table.column_count, look)
        base = self._base(item, RowKind.LINE)
        for row, column, text in table.cells():
            cell = grid.cellAt(row, column)
            cell_look = base
            if row == 0 and table.header:
                cell_look = QTextCharFormat(base)
                cell_look.setFontWeight(QFont.Weight.DemiBold)
                tint = cell.format().toTableCellFormat()
                tint.setBackground(QColor(tokens.surface_raised))
                cell.setFormat(tint)
            cursor = cell.firstCursorPosition()
            self._plain(cursor, text, cell_look, text)
        self._close(container)

    def _equation(self, item: TreeNode, indent: int) -> None:
        tokens = self.look.tokens
        node = item.node
        _, _, top, bottom = ROW_LOOK[RowKind.EQUATION]
        base = self._base(item, RowKind.EQUATION)
        px = base.fontPointSize() / POINTS_PER_PX
        colour = base.foreground().color().name()
        drawn = render(node.content, px, colour, self.look.math_font)
        highlight = highlight_of(frozenset(m.format for m in node.marks))
        back = getattr(tokens, highlight.value) if highlight is not None else ""
        self._block(top, bottom, indent, centre=True)
        renderer = QSvgRenderer(QByteArray(drawn.svg.encode("utf-8"))) if drawn.ok else None
        if renderer is not None and renderer.isValid():
            look = QTextCharFormat()
            look.setObjectType(EQUATION_OBJECT)
            look.setProperty(SVG_PROPERTY, QByteArray(drawn.svg.encode("utf-8")))
            look.setProperty(SOURCE_PROPERTY, node.content)
            look.setProperty(BACK_PROPERTY, back)
            look.setProperty(PAPER_PROPERTY, tokens.surface)
            self.cursor.insertText("\ufffc", look)
            return
        # LaTeX the app cannot draw: its source, in the code font, as the reader shows it.
        code = QTextCharFormat(base)
        code.setFontFamilies([code_family()])
        code.setBackground(QColor(back or tokens.surface_raised))
        self.cursor.insertText(node.content.replace("\n", LINE_SEPARATOR), code)


def _is_pill(item: TreeNode, parent: TreeNode | None) -> bool:
    """``NoteView._is_pill``: whether a line shows as a pill."""
    node = item.node
    if node.type is not NodeType.LINE or callout_of(node) is not None:
        return False
    if node.style.pill is not None:
        return node.style.pill
    if parent is None or parent.node.type is not NodeType.CHAPTER:
        return False
    siblings = parent.children
    index = next(i for i, s in enumerate(siblings) if s is item)
    return shows_as_pill(node, parent.node, [s.node for s in siblings[:index]])


def build_document(
    forest: Sequence[TreeNode], library_dir: Path, look: PdfLook
) -> tuple[QTextDocument, list[str]]:
    """The note as a document ready to print, and the pictures whose file is gone."""
    builder = _Builder(look, library_dir)
    builder.add(forest)
    return builder.document, builder.missing


def _cards(document: QTextDocument) -> list[QTextFrame]:
    """The cards and callouts, each card before the callouts inside it."""
    cards = [f for f in document.rootFrame().childFrames() if f.format().property(CARD_PROPERTY)]
    inside = (
        (c, [f for f in c.childFrames() if f.format().property(CARD_PROPERTY)]) for c in cards
    )
    return [frame for card, boxes in inside for frame in (card, *boxes)]


def _line_spans(document: QTextDocument, frame: QTextFrame) -> list[tuple[float, float]]:
    """The top and bottom of every line of text inside ``frame`` (tables included), in
    document coordinates: where the lines really are, after page breaks moved them."""
    layout = document.documentLayout()
    spans: list[tuple[float, float]] = []
    block = document.findBlock(frame.firstPosition())
    while block.isValid() and block.position() <= frame.lastPosition():
        lines = block.layout()
        # The block's place; a line a page break pushed down has that in its own ``y``.
        top = layout.blockBoundingRect(block).top()
        for i in range(lines.lineCount()):
            line = lines.lineAt(i)
            spans.append((top + line.y(), top + line.y() + line.height()))
        block = block.next()
    return spans


@dataclass(frozen=True)
class PageBox:
    """One page's part of a card or a callout."""

    page: int
    rect: QRectF
    preset: Callout | None = None  # a callout's (task 8.13)
    icon_y: float | None = None  # the middle of its first line, on the page it starts on


def card_boxes(document: QTextDocument, scale: float) -> list[tuple[int, QRectF]]:
    """The boxes of ``page_boxes`` as ``(page, rect)``."""
    return [(box.page, box.rect) for box in page_boxes(document, scale)]


def page_boxes(document: QTextDocument, scale: float) -> list[PageBox]:
    """Each card's and callout's box on each page it is on, in document coordinates:
    around the card's lines on that page, so a card split by a page break is two boxes
    and never runs into the margins. ``scale``: device pixels per px."""
    page_height = document.pageSize().height()
    pad = (CARD_PADDING + CARD_BORDER) * scale
    boxes: list[PageBox] = []
    for frame in _cards(document):
        outer = document.documentLayout().frameBoundingRect(frame)
        name = frame.format().property(CALLOUT_PROPERTY)
        preset = Callout(name) if name else None
        pages: dict[int, tuple[float, float]] = {}
        spans = _line_spans(document, frame)
        middle = sum(spans[0]) / 2 if preset is not None and spans else None
        for top, bottom in spans:
            page = int((top + bottom) / 2 // page_height)
            low, high = pages.get(page, (top, bottom))
            pages[page] = (min(low, top), max(high, bottom))
        for index, (page, (top, bottom)) in enumerate(sorted(pages.items())):
            rect = QRectF(outer.left(), top - pad, outer.width(), bottom - top + 2 * pad)
            boxes.append(PageBox(page, rect, preset, middle if index == 0 else None))
    return boxes


def paint_boxes(
    painter: QPainter, boxes: Sequence[PageBox], tokens: ThemeTokens, scale: float
) -> None:
    """One page's cards and callouts, behind its text."""
    radius = CARD_RADIUS * scale
    for box in boxes:
        if box.preset is None:
            painter.setPen(QPen(QColor(tokens.border), CARD_BORDER * scale))
            painter.setBrush(QColor(tokens.surface_sunken))
            painter.drawRoundedRect(box.rect, radius, radius)
            continue
        paint_box(painter, box.rect, box.preset, tokens, radius, scale)
        if box.icon_y is not None:
            shape = svg(CALLOUT_ICONS[box.preset], tone(tokens, box.preset))
            size = ICON_SIZE * scale
            left = box.rect.left() + CARD_PADDING * scale
            place = QRectF(left, box.icon_y - size / 2, size, size)
            QSvgRenderer(QByteArray(shape.encode("utf-8"))).render(painter, place)


def lay_out_in_steps(document: QTextDocument) -> None:
    """Lay ``document`` out a few blocks at a time. PySide keeps Python's lock through one
    Qt call, so laying out a long note in one go (``pageCount``) would hold the window still
    while a worker thread prints it; Qt lays out lazily, up to the block asked about."""
    layout = document.documentLayout()
    for number in range(0, document.blockCount(), LAYOUT_STEP):
        layout.blockBoundingRect(document.findBlockByNumber(number))
        time.sleep(0)  # let the UI thread run
    layout.documentSize()


def print_pages(document: QTextDocument, writer: QPdfWriter, tokens: ThemeTokens) -> None:
    """Lay ``document`` (from ``build_document``: it has the 2 cm margins) out on
    ``writer``'s pages, and paint them:
    each page's card boxes, its text, and its number in the footer. Like
    ``QTextDocument.print_``, which would fill a card's background across page breaks."""
    layout = document.documentLayout()
    layout.setPaintDevice(writer)
    scale = writer.logicalDpiY() / SOURCE_DPI
    page = QRectF(0, 0, writer.width(), writer.height())
    document.setPageSize(page.size())
    lay_out_in_steps(document)
    boxes = page_boxes(document, scale)
    margin = PAGE_MARGIN * scale
    font = document.defaultFont()
    painter = QPainter(writer)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for index in range(document.pageCount()):
            if index and not writer.newPage():
                raise OSError("the PDF could not be written")
            top = index * page.height()
            painter.save()
            painter.translate(0, -top)
            paint_boxes(painter, [box for box in boxes if box.page == index], tokens, scale)
            context = QAbstractTextDocumentLayout.PaintContext()
            context.clip = page.translated(0, top)
            context.palette.setColor(QPalette.ColorRole.Text, QColor(tokens.text))
            layout.draw(painter, context)  # one page per call: see ``lay_out_in_steps``
            painter.restore()
            time.sleep(0)
            painter.setFont(font)
            painter.setPen(QColor(tokens.text_muted))
            metrics = QFontMetricsF(font, writer)
            number = str(index + 1)
            painter.drawText(
                QPointF(
                    page.width() - margin - metrics.horizontalAdvance(number),
                    page.height() - margin + metrics.ascent() + 5 * writer.logicalDpiY() / 72,
                ),
                number,
            )
    finally:
        painter.end()


def write_pdf(
    forest: Sequence[TreeNode], library_dir: Path, target: Path, look: PdfLook
) -> ExportResult:
    """Write ``forest`` to the PDF ``target``, replacing a file already there. Safe on a
    worker thread. The PDF is written beside ``target`` first and moved there at the end,
    so a failure never leaves half a file. Raises ``OSError`` if it cannot be written."""
    document, missing = build_document(forest, library_dir, look)
    folder = target.parent
    folder.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=folder, prefix=".export-", suffix=PDF_SUFFIX)
    os.close(handle)
    try:
        writer = QPdfWriter(temporary)
        writer.setResolution(WRITER_DPI)
        writer.setTitle(look.title)
        writer.setCreator("Notes Helper")
        writer.setPageLayout(
            QPageLayout(
                QPageSize(look.page),
                QPageLayout.Orientation.Portrait,
                QMarginsF(0, 0, 0, 0),  # the document keeps 2 cm margins of its own
            )
        )
        print_pages(document, writer, look.tokens)
        del writer  # closes the file
        if Path(temporary).stat().st_size == 0:
            raise OSError("the PDF could not be written")
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return ExportResult(target, (), tuple(missing), {})
