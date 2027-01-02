"""Take the screenshots of the Getting started guide (task 9.18).

It makes a library of made-up notes in a temporary folder, drives the real app through each
step without showing a window, and writes the pictures to ``src/notes_helper/ui/help/pictures``.
Take them again after a change to the look or to a screen they show.

Usage::

    uv run python tools/guide_pictures.py              # all of them
    uv run python tools/guide_pictures.py import card  # those whose name starts so

One set, in the app's default Dark. Each is taken at twice its size, so it stays sharp on a
screen with large text, and kept as a lossless WebP. ``tests/test_v14_wrap_up.py`` checks that
every picture the guide names is there and that together they stay under 2 MB.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))  # its PDF builder
# Before Qt starts: no window on the screen, two pixels for each one, the computer's fonts.
# Qt keeps menus on the screen, and its own idea of one is only 800 px wide. The path of the
# file must not have a drive in it, so Qt reads it from the folder the tool works in.
WORK: Final = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.chdir(WORK.name)
SCREEN: Final = {"name": "screen", "x": 0, "y": 0, "width": 3840, "height": 2400}
Path("screen.json").write_text(
    json.dumps({"screens": [SCREEN | {"logicalDpi": 96, "logicalBaseDpi": 96, "dpr": 1}]})
)
os.environ["QT_QPA_PLATFORM"] = "offscreen:configfile=screen.json"
os.environ["QT_SCALE_FACTOR"] = "2"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QImageWriter, QPainter, QPainterPath, QPen  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QWidget  # noqa: E402

from notes_helper.app import apply_theme  # noqa: E402
from notes_helper.core import geometry, geometry_tikz  # noqa: E402
from notes_helper.core.board import Arrow, Board, Card, Line  # noqa: E402
from notes_helper.core.callout import Callout  # noqa: E402
from notes_helper.core.chart import Chart, ChartKind  # noqa: E402
from notes_helper.core.flashcards import Grade, Memory, Phase  # noqa: E402
from notes_helper.core.geometry_rules import Made, Rule  # noqa: E402
from notes_helper.core.graph import (  # noqa: E402
    FitLabel,
    Graph,
    GraphLine,
    Shade,
    ShadeValue,
    View,
)
from notes_helper.core.graph_edit import Sketch  # noqa: E402
from notes_helper.core.marks import Format, Link, Mark, Marks  # noqa: E402
from notes_helper.core.model import NodeType, Style  # noqa: E402
from notes_helper.core.settings_defs import Motion, WorkshopTool  # noqa: E402
from notes_helper.core.table import Table  # noqa: E402
from notes_helper.db import Repository, connect  # noqa: E402
from notes_helper.ui import motion  # noqa: E402
from notes_helper.ui.help.guide_notebook import PICTURES_DIR  # noqa: E402
from notes_helper.ui.help.tips import TIPS  # noqa: E402
from notes_helper.ui.library.import_screen import ImportScreen  # noqa: E402
from notes_helper.ui.library.notebooks_screen import NotebooksScreen  # noqa: E402
from notes_helper.ui.main_window import MainWindow  # noqa: E402
from notes_helper.ui.notemate.files import NotemateFiles  # noqa: E402
from notes_helper.ui.reader.backlinks import BacklinksPanel  # noqa: E402
from notes_helper.ui.reader.node_row import NodeRow  # noqa: E402
from notes_helper.ui.reader.pdf_place import PdfMode  # noqa: E402
from notes_helper.ui.reader.reader_screen import ReaderScreen  # noqa: E402
from notes_helper.ui.settings import store  # noqa: E402
from notes_helper.ui.settings.store import AppSettings  # noqa: E402
from notes_helper.ui.text_formats import load_maths_fonts  # noqa: E402
from notes_helper.ui.theme import DARK  # noqa: E402
from notes_helper.ui.workshop.screen import WorkshopScreen  # noqa: E402
from pdf_builder import PageSpec, build_pdf  # noqa: E402

LEFT: Final = Qt.MouseButton.LeftButton
PLAIN: Final = Qt.KeyboardModifier.NoModifier
RING: Final = "#ffb454"  # round what the step is about: no colour the app itself uses there
MENU_CORNER: Final = 11
LECTURE: Final = (
    ("Photosynthesis", ("Plants turn light into chemical energy", "It happens in chloroplasts")),
    (
        "The light reactions",
        ("Take place in the thylakoid membrane", "Water is split", "Make ATP and NADPH"),
    ),
    (
        "The Calvin cycle",
        ("Takes place in the stroma", "Fixes carbon dioxide", "Uses the ATP and NADPH"),
    ),
    ("What limits the rate", ("Light intensity", "Carbon dioxide", "Temperature")),
)


# The made-up notes


@dataclass(frozen=True)
class Row:
    type: NodeType
    text: str
    children: tuple[Row, ...] = ()
    marked: tuple[tuple[str, Format], ...] = ()  # words of the text, and their highlight
    hidden: bool = False  # those words are blanks in study mode
    card: bool = False
    callout: Callout | None = None
    link: str = ""  # the text of the row the end of this one links to


def chapter(text: str, *children: Row) -> Row:
    return Row(NodeType.CHAPTER, text, children)


def heading(text: str, *children: Row, card: bool = False) -> Row:
    return Row(NodeType.HEADING, text, children, card=card)


def line(text: str, *marked: tuple[str, Format], hidden: bool = False, link: str = "") -> Row:
    return Row(NodeType.LINE, text, marked=marked, hidden=hidden, link=link)


YELLOW, GREEN, BLUE = (
    Format.HIGHLIGHT_YELLOW,
    Format.HIGHLIGHT_GREEN,
    Format.HIGHLIGHT_BLUE,
)
RATES: Final = Table(
    (("Temperature", "Rate"), ("20 °C", "2.1"), ("30 °C", "4.4"), ("40 °C", "7.9"), ("50 °C", "3")),
    header=True,
)
CELLS: Final = chapter(
    "Cells",
    heading("Mitochondria", line("Release the energy in glucose"), line("Make most of the ATP")),
    heading("Ribosomes", line("Build proteins from amino acids")),
    heading("Chloroplasts", line("Only in plants and algae"), line("Hold the chlorophyll")),
)
MEMBRANES: Final = chapter(
    "Membranes",
    heading("Diffusion", line("From a high to a low concentration"), line("Needs no energy")),
    heading("Active transport", line("Against the gradient"), line("Uses ATP and a protein pump")),
    heading("Osmosis", line("Water, across a partially permeable membrane")),
)
ENZYMES: Final = chapter(
    "Enzymes",
    heading(
        "What an enzyme does",
        line("Speeds up a reaction and is not used up"),
        line("Lowers the activation energy", ("activation energy", YELLOW), hidden=True),
        line("The substrate binds at the active site", ("active site", YELLOW), hidden=True),
        line("Most enzymes are proteins", ("proteins", YELLOW), hidden=True),
        card=True,
    ),
    heading(
        "What changes the rate",
        line("Temperature, until the enzyme loses its shape"),
        line("pH: pepsin works best at 2, amylase at 7"),
        line("How much substrate there is"),
        card=True,
    ),
    heading(
        "Inhibitors",
        line("A competitive one takes the active site"),
        line("Another kind binds elsewhere and changes the shape"),
        card=True,
    ),
)
WEEKS: Final = (("Week 1: Cells", CELLS), ("Week 2: Membranes", MEMBRANES))
ENZYMES_TITLE: Final = "Week 3: Enzymes"


def lecture_pdf(path: Path) -> Path:
    """A short lecture with what an import leaves out: a header and page numbers."""
    pages = []
    for number, (title, points) in enumerate(LECTURE, start=1):
        page = PageSpec(width=720, height=405)
        page.text("Biology 1, week 4", 560, 14, size=10)
        page.text(title, 48, 48, size=30)
        for index, point in enumerate(points):
            page.text(f"• {point}", 64, 118 + index * 40, size=18)
        page.text(str(number), 690, 380, size=10)
        pages.append(page)
    return build_pdf(path, pages)


class Studio:
    """The app with a made-up library, and a camera."""

    def __init__(self, app: QApplication, folder: Path, wanted: tuple[str, ...]) -> None:
        self.app, self.folder, self.wanted = app, folder, wanted
        self.library = folder / "library"
        self.conn = connect(folder / "library.db")
        self.repo = Repository(self.conn)
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.prefs = AppSettings(settings)
        self.rows: dict[str, int] = {}  # the id of each made-up row, by its text
        self.biology = self.repo.create_notebook("Biology").id
        self.notes = {title: self.write(self.biology, title, tree) for title, tree in WEEKS}
        self.enzymes = self.write(self.biology, ENZYMES_TITLE, ENZYMES)
        self.pdf = lecture_pdf(folder / "Week 4 - Photosynthesis.pdf")
        self.window = MainWindow(
            ImportScreen(self.repo, folder / "library.db", self.library, prefs=self.prefs),
            notebooks_screen=NotebooksScreen(self.repo, self.library, settings=settings),
            prefs=self.prefs,
        )
        for tip in TIPS:  # they show once, and would be in the way
            self.prefs.set_tip_seen(tip.name)
        self.window.resize(1180, 800)
        self.window.show()
        self.window.activateWindow()
        self.settle()
        assert self.window.reader is not None
        self.reader: ReaderScreen = self.window.reader

    # The library

    def write(self, notebook: int, title: str, *trees: Row) -> int:
        note = self.repo.create_note(notebook, title).id
        for tree in trees:
            self.add(note, tree)
        return note

    def add(self, note: int, row: Row, parent: int | None = None) -> int:
        marks: list[Mark] = []
        for words, colour in row.marked:
            start = row.text.index(words)
            marks.append(Mark(start, start + len(words), colour))
            if row.hidden:
                marks.append(Mark(start, start + len(words), Format.HIDDEN))
        if row.link:
            start = row.text.index(row.link)
            marks.append(Mark(start, start + len(row.link), Link(self.rows[row.link])))
        made: Marks = tuple(marks)
        style = Style(callout=row.callout, card=True if row.card else None)
        node = self.repo.add_node(
            note, row.type, row.text, parent_id=parent, style=style, marks=made
        )
        self.rows[row.text] = node.id
        for child in row.children:
            self.add(note, child, node.id)
        return node.id

    # Driving the app

    def settle(self, seconds: float = 0.3) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.processEvents()

    def wait(self, done: Callable[[], bool], seconds: float = 30) -> None:
        end = time.monotonic() + seconds
        while not done():
            if time.monotonic() > end:
                raise TimeoutError("the app did not get there")
            self.app.processEvents()

    def open(self, note: int, *, edit: bool = False) -> ReaderScreen:
        self.window.open_notebook(self.biology, note)
        self.settle()
        if edit:
            assert self.reader.enter_edit_mode()
            self.settle()
        return self.reader

    def row(self, text: str) -> NodeRow:
        row = self.reader.note_view.row(self.rows[text])
        assert row is not None
        return row

    def click(self, widget: QWidget, at: QPoint | None = None) -> None:
        QTest.mouseClick(widget, LEFT, PLAIN, at or widget.rect().center())
        self.settle(0.1)

    def type(self, text: str) -> None:
        focused = QApplication.focusWidget()
        assert focused is not None
        QTest.keyClicks(focused, text)

    def key(self, key: Qt.Key, modifiers: Qt.KeyboardModifier = PLAIN) -> None:
        focused = QApplication.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, key, modifiers)

    def workshop(self, tool: WorkshopTool) -> WorkshopScreen:
        self.window.open_workshop()
        shop = self.window.workshop
        assert shop is not None
        shop.show_all()
        shop.tool_buttons[tool].click()
        self.settle()
        return shop

    # The camera

    def at(self, widget: QWidget, rect: QRect) -> QRect:
        """``rect`` of ``widget``, in the window."""
        origin = self.window.mapFromGlobal(widget.mapToGlobal(rect.topLeft()))
        return QRect(origin, rect.size())

    def box(self, *widgets: QWidget, pad: int = 0) -> QRect:
        """What the widgets take up in the window, with ``pad`` around them."""
        found = QRect()
        for widget in widgets:
            found = found.united(self.at(widget, widget.rect()))
        return found.adjusted(-pad, -pad, pad, pad)

    def item(self, menu: QMenu, text: str) -> QRect:
        """The entry of an open menu whose text starts so, in the window."""
        action = next(a for a in menu.actions() if a.text().startswith(text))
        menu.setActiveAction(action)
        return self.at(menu, menu.actionGeometry(action))

    def shoot(
        self,
        name: str,
        area: QRect,
        *,
        rings: tuple[QRect, ...] = (),
        over: tuple[QWidget, ...] = (),
    ) -> None:
        """Save ``area`` of the window as picture ``name``, with the menus in ``over`` (each
        is a window of its own) drawn where they are, and a ring round each of ``rings``."""
        if self.wanted and not name.startswith(self.wanted):
            return
        self.settle()
        whole = self.window.grab()
        ratio = whole.devicePixelRatio()
        painter = QPainter(whole)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for menu in over:  # without what is behind its round corners
            place, shape = self.box(menu), QPainterPath()
            shape.addRoundedRect(QRectF(place), MENU_CORNER, MENU_CORNER)
            painter.setClipPath(shape)
            painter.drawPixmap(place.topLeft(), menu.grab())
        painter.setClipping(False)
        painter.setPen(QPen(QColor(RING), 2.5))
        for ring in rings:
            painter.drawRoundedRect(QRectF(ring), 12, 12)
        painter.end()
        area = area.intersected(self.window.rect())
        cut = whole.copy(
            QRect(
                round(area.x() * ratio),
                round(area.y() * ratio),
                round(area.width() * ratio),
                round(area.height() * ratio),
            )
        )
        image = cut.toImage().convertToFormat(QImage.Format.Format_RGB888)
        image.setDevicePixelRatio(1)
        PICTURES_DIR.mkdir(exist_ok=True)
        target = PICTURES_DIR / f"{name}.webp"
        writer = QImageWriter(str(target))  # WebP, by its name
        writer.setQuality(100)  # lossless
        if not writer.write(image):
            raise OSError(f"could not write {target}: {writer.errorString()}")
        print(f"{name}: {image.width()} x {image.height()}, {target.stat().st_size // 1024} KB")


# The pictures, note by note

Take = Callable[[Studio], None]
TAKES: Final[list[tuple[tuple[str, ...], Take]]] = []


def takes(*names: str) -> Callable[[Take], Take]:
    """The pictures the function takes. Each function gets a library of its own."""

    def register(take: Take) -> Take:
        TAKES.append((names, take))
        return take

    return register


@takes("notebook")
def take_notebook(studio: Studio) -> None:
    studio.open(studio.enzymes)
    studio.shoot("notebook", QRect(0, 0, 900, 440))


@takes("import-menu", "import-files", "import-done", "split", "crop", "review")
def take_import(studio: Studio) -> None:
    window, reader = studio.window, studio.reader
    window.open_notebook(studio.biology)
    studio.settle()
    menu = reader.add_menu
    menu.popup(reader.add_button.mapToGlobal(QPoint(0, reader.add_button.height() + 4)))
    item = menu.actionGeometry(reader.import_action)
    item.translate(studio.box(menu).topLeft())
    studio.shoot(
        "import-menu",
        QRect(60, 74, 660, 230),
        rings=(studio.box(reader.add_button, pad=3), item),
        over=(menu,),
    )
    menu.hide()
    window.show_import(studio.biology)
    form = window._import_screen
    assert form is not None
    form.set_pdf(studio.pdf)
    studio.settle()
    studio.shoot(
        "import-files",
        studio.box(form, pad=12),
        rings=(studio.box(form.import_button, pad=4),),
    )
    form.start_import()
    studio.wait(lambda: not form.is_open)
    studio.settle()
    banner = studio.box(reader.left_out_banner)
    studio.shoot("import-done", QRect(banner.x() - 22, 84, 800, 320), rings=(banner,))

    # Split and the crop tool, on the same note
    reader.left_out_banner.hide()
    window.resize(1400, 800)
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    studio.settle(1.5)
    pane = reader.pdf_pane
    studio.shoot("split", QRect(studio.box(reader.sidebar).right(), 72, 1080, 520))
    reader.page_tools.toggle_crop()
    studio.settle()
    slot = pane.canvas.slot(1)
    assert slot is not None
    overlay = pane.crop_overlay
    start = slot.topLeft() + QPoint(slot.width() // 16, slot.height() // 4)
    end = slot.topLeft() + QPoint(slot.width() * 3 // 4, slot.height() // 2)
    QTest.mousePress(overlay, LEFT, PLAIN, start)
    QTest.mouseMove(overlay, (start + end) / 2)
    QTest.mouseMove(overlay, end)
    QTest.mouseRelease(overlay, LEFT, PLAIN, end)
    studio.settle(0.6)
    where, choices = studio.box(pane), pane.crop_menu
    assert choices is not None
    studio.shoot("crop", QRect(where.x(), where.y(), where.width(), 420), over=(choices,))
    choices.hide()
    reader.page_tools.toggle_crop()
    reader.pdf.set_pdf_mode(PdfMode.NOTES)
    reader.leave_edit_mode()

    # The review of the same file
    window.resize(1180, 800)
    studio.prefs.set(store.REVIEW_IMPORTS, True)
    window.show_import(studio.biology)
    form.set_pdf(studio.pdf)
    form.start_import()
    studio.wait(lambda: window.review_screen is not None)
    review = window.review_screen
    assert review is not None
    studio.settle(1)
    studio.click(review.groups()[0].header)
    studio.settle()
    studio.shoot("review", QRect(60, 0, 1120, 620))


@takes("blank-note")
def take_blank_note(studio: Studio) -> None:
    notes = (
        heading("Homeostasis", line("Keeps the inside of the body steady")),
        heading("Negative feedback", line("A change sets off its own opposite")),
    )
    note = studio.write(studio.biology, "Week 5: Homeostasis", *notes)
    reader = studio.open(note, edit=True)
    studio.settle()
    reader.note_view.edit(studio.rows["A change sets off its own opposite"])
    studio.key(Qt.Key.Key_Return)
    studio.type("Too hot: sweat")
    studio.shoot("blank-note", QRect(60, 72, 1000, 440))


@takes("home", "home-filter", "search-all")
def take_home(studio: Studio) -> None:
    repo, window = studio.repo, studio.window
    tags = [repo.create_tag("Sem 1", "tag_grey"), repo.create_tag("Exam soon", "tag_orange")]
    chemistry = repo.create_notebook("Organic Chemistry").id
    calculus = repo.create_notebook("Calculus II").id
    law = repo.create_notebook("Contract Law").id
    studio.write(chemistry, "Reaction rates", heading("Catalysts", line("Enzymes are catalysts")))
    studio.write(calculus, "Integrals", heading("By parts"))
    studio.write(law, "Offer and acceptance", heading("When a contract is made"))
    studio.write(law, "Consideration", heading("Something of value"))
    for book, tag in ((studio.biology, tags[1]), (chemistry, tags[0]), (calculus, tags[1])):
        repo.set_notebook_tag(book, tag.id, True)
    home = window.notebooks_screen
    assert home is not None
    window.resize(1400, 800)
    repo.set_pinned(studio.biology, True)
    window.show_notebooks()
    home.reload()
    studio.settle()
    cards = studio.box(*home.cards())
    studio.shoot("home", QRect(60, 0, 1340, cards.bottom() + 24))
    menu = home.sort_menu
    menu.popup(home.sort_button.mapToGlobal(QPoint(0, home.sort_button.height() + 4)))
    button = studio.box(home.sort_button)
    shown = studio.box(menu)
    area = QRect(shown.center().x() - 400, 0, 760, shown.bottom() + 20)
    studio.shoot("home-filter", area, rings=(button.adjusted(-3, -3, 3, 3),), over=(menu,))
    menu.hide()
    home.focus_search()
    studio.type("ATP")
    studio.settle(1)
    studio.shoot("search-all", QRect(60, 0, 1340, 420))


@takes("bin")
def take_bin(studio: Studio) -> None:
    repo, window, now = studio.repo, studio.window, datetime.now(UTC)
    old = repo.create_notebook("Chemistry, old notes").id
    for title in ("Atoms", "Bonds", "Acids and bases"):
        studio.write(old, title, heading("Summary"))
    gone = studio.write(studio.biology, "Week 2, second try", heading("Cells"))
    board = repo.create_board(studio.biology, "Energy in the cell").note_id
    repo.save_board(board, Board("Energy in the cell", (Card(-1, 0, 0, text="ATP"),)))
    repo.bin_notebook(old, now - timedelta(days=25))
    repo.bin_note(board, now - timedelta(days=6))
    repo.bin_note(gone, now)
    home = window.notebooks_screen
    assert home is not None
    window.resize(960, 640)
    window.show_notebooks()
    home.reload()
    studio.settle()
    popup = home.open_bin()
    assert popup is not None
    studio.settle()
    studio.shoot("bin", studio.box(popup, pad=8))
    popup.reject()


@takes("highlight", "search")
def take_reading(studio: Studio) -> None:
    reader = studio.open(studio.enzymes)
    text = "Speeds up a reaction and is not used up"
    row = studio.row(text)
    QTest.mousePress(row, LEFT, PLAIN, row.caret_rect(0).center().toPoint())
    for index in (8, 16, 20):
        QTest.mouseMove(row, row.caret_rect(index).center().toPoint())
    QTest.mouseRelease(row, LEFT, PLAIN, row.caret_rect(20).center().toPoint())
    studio.settle()
    studio.click(reader.marker.icon)
    box = studio.box(row)
    studio.shoot("highlight", QRect(box.x() - 40, 78, 760, 260))
    studio.key(Qt.Key.Key_Escape)
    reader.finder.focus_search()
    studio.type("active site")
    studio.settle(0.6)
    bar = studio.box(reader.search)
    studio.shoot("search", QRect(300, 0, 880, 420), rings=(bar.adjusted(-4, -4, 4, 4),))


@takes("focus", "outline")
def take_focus(studio: Studio) -> None:
    reader = studio.open(studio.enzymes)
    reader.outliner.set_outline_open(True)
    studio.settle()
    side = studio.box(reader.sidebar)
    studio.shoot("outline", QRect(60, 72, 860, 380))
    reader.outliner.set_outline_open(False)
    reader.focus_mode.hoist(studio.rows["Inhibitors"])
    studio.settle()
    studio.shoot("focus", QRect(side.right(), 72, 800, 230))


@takes("edit-mode", "delete-menu", "move-under")
def take_edit(studio: Studio) -> None:
    reader = studio.open(studio.enzymes, edit=True)
    studio.click(studio.row("Inhibitors"), QPoint(120, 14))
    studio.key(Qt.Key.Key_Escape)
    studio.settle()
    left = studio.box(reader.sidebar).right()
    studio.shoot("edit-mode", QRect(left, 0, 1180 - left, 420))
    studio.window.resize(1360, 800)
    studio.settle()
    toolbar = reader.toolbar
    studio.click(toolbar.delete_button)
    studio.settle()
    popover = toolbar.delete_popover
    shown = studio.box(popover)
    studio.shoot("delete-menu", QRect(shown.right() - 700, 66, 740, 240), over=(popover,))
    popover.hide()
    studio.window.resize(1000, 640)
    studio.settle()
    studio.click(studio.row(ENZYMES.children[2].children[0].text), QPoint(200, 12))
    QTest.mouseClick(
        studio.row(ENZYMES.children[2].children[1].text),
        LEFT,
        Qt.KeyboardModifier.ControlModifier,
        QPoint(200, 12),
    )
    popup = reader.tools.move_under()
    assert popup is not None
    studio.settle()
    studio.type("what ch")
    studio.shoot("move-under", studio.box(popup, pad=16))


@takes("table")
def take_table(studio: Studio) -> None:
    node = studio.repo.add_node(
        studio.enzymes,
        NodeType.TABLE,
        RATES.to_json(),
        parent_id=studio.rows["What changes the rate"],
    )
    studio.window.resize(1180, 1500)
    reader = studio.open(studio.enzymes, edit=True)
    row = reader.note_view.row(node.id)
    assert row is not None
    reader.note_view.ensureWidgetVisible(row)
    studio.settle()
    reader.note_view.edit(node.id)
    studio.settle()
    menu = reader.note_view.menus.row_menu(row)
    where = studio.box(row)
    menu.popup(studio.window.mapToGlobal(QPoint(where.x() + 460, where.y() - 60)))
    studio.settle()
    studio.shoot(
        "table",
        QRect(where.x() - 40, studio.box(menu).y() - 24, 840, 420),
        over=(menu,),
    )
    menu.hide()


@takes("link-list", "link-chip")
def take_links(studio: Studio) -> None:
    text = "Its energy comes from Mitochondria"
    note = studio.notes["Week 2: Membranes"]
    studio.add(note, line(text, link="Mitochondria"), studio.rows["Active transport"])
    typed = "Needs ATP, see "
    studio.add(studio.enzymes, line(typed), studio.rows["What an enzyme does"])
    reader = studio.open(studio.enzymes, edit=True)
    reader.note_view.edit(studio.rows[typed])
    studio.settle()
    studio.key(Qt.Key.Key_End)
    studio.type("[[act")
    studio.settle(0.6)
    where = studio.box(studio.row(typed))
    studio.shoot("link-list", QRect(where.x() - 60, where.y() - 110, 800, 300))
    studio.key(Qt.Key.Key_Escape)
    reader.leave_edit_mode()
    studio.open(studio.notes["Week 1: Cells"])
    target = studio.row("Mitochondria")
    panel = target.panel
    assert isinstance(panel, BacklinksPanel)
    panel.set_open(True)
    studio.settle()
    where = studio.box(target)
    studio.shoot("link-chip", QRect(where.x() - 40, 78, 760, 330))


CHART: Final = Chart(
    ChartKind.BAR,
    Table(
        (
            ("Temperature", "Pepsin", "Amylase"),
            ("20", "2.1", "1.8"),
            ("30", "4.4", "3.9"),
            ("40", "7.9", "7.2"),
            ("50", "3.0", "4.1"),
        ),
        header=True,
    ),
)
TRIANGLE: Final = r"""
\begin{tikzpicture}
\coordinate (O) at (0, 0);
\coordinate (A) at (-3, 0);
\coordinate (B) at (3, 0);
\coordinate (C) at (1.2, 2.75);
\draw (O) circle (3);
\draw (A) -- (B) -- (C) -- cycle;
\pic [draw, "$90^\circ$", angle radius=9mm, angle eccentricity=1.7] {angle = A--C--B};
\fill (O) circle (2pt) node[below] {$O$};
\fill (A) circle (2pt) node[left] {$A$};
\fill (B) circle (2pt) node[right] {$B$};
\fill (C) circle (2pt) node[above right] {$C$};
\end{tikzpicture}
"""


def tangents() -> geometry.Diagram:
    """Two tangents from P, which follow it, with their lengths and the angle between them."""
    touch = [
        geometry.Point(name, 0, 0, name, made=Rule(Made.TANGENT, ("P", "O"), end, circle=0))
        for name, end in (("A", 1), ("B", -1))
    ]
    points = (geometry.Point("O", -2, 0, "O"), geometry.Point("P", 3, 0, "P"), *touch)
    measured = geometry.Edge(measured=True)
    return geometry.Diagram(
        points,
        (
            geometry.Circle("O", 2.5),
            geometry.Line("P", "A", measured, colour="blue"),
            geometry.Line("P", "B", measured, colour="blue"),
            geometry.Angle("A", "P", "B", measured=True),
        ),
    )


@takes(
    "chart",
    "diagram",
    "diagram-construct",
    "graph-shade",
    "graph-fit",
    "graph-region",
    "graph-chance",
    "graph-complex",
)
def take_drawings(studio: Studio) -> None:
    code = geometry_tikz.from_tikz(TRIANGLE)
    assert not code.problems, code.problems
    shaded = Graph(
        (GraphLine("y = x^2 - 4 {-2 < x < 3}", shade=Shade(None, ShadeValue.AREA)),),
        View(-5, 5, -5.5, 6),
    )
    points = "(1, 2.2), (2, 3.9), (3, 6.4), (4, 7.7), (5, 10.4), (6, 11.8)"
    fitted = Graph((GraphLine(points, fit=FitLabel.R_SQUARED),), View(-1, 9, -1, 14))
    region = Graph(
        (
            GraphLine("y <= -x + 6"),
            GraphLine("y <= 2x", "green"),
            GraphLine("y > 1", "yellow"),
        ),
        View(-2, 8, -1.5, 6.5),
        corners=True,
    )
    chance = Graph(
        (
            GraphLine("y = binomial(n, p) {4 <= x <= 6}"),
            GraphLine("n = 10", low=1, high=100),
            GraphLine("p = 0.5", low=0, high=1),
        ),
        View(-1, 11, -0.03, 0.29),
    )
    plane = Graph(
        (GraphLine("w = 3 + 4i", polar=True), GraphLine("|z - 2| = 3", "green")),
        View(-5, 8, -4.5, 6),
    ).in_complex(True)
    parent = studio.rows["What changes the rate"]
    ids = [
        studio.repo.add_node(
            studio.enzymes, NodeType.IMAGE, "", parent_id=parent, graph=source.to_json()
        ).id
        for source in (CHART, code.diagram, shaded, fitted, tangents(), region, chance, plane)
    ]
    studio.window.resize(960, 640)
    reader = studio.open(studio.enzymes, edit=True)
    chart = reader.drawings.edit_chart(ids[0])
    assert chart is not None
    studio.shoot("chart", studio.box(chart, pad=8))
    chart.reject()
    studio.settle()
    for name, node_id in (("diagram", ids[1]), ("diagram-construct", ids[4])):
        diagram = reader.drawings.edit_diagram(node_id)
        assert diagram is not None
        studio.shoot(name, studio.box(diagram, pad=8))
        diagram.reject()
        studio.settle()
    for name, node_id in (
        ("graph-shade", ids[2]),
        ("graph-fit", ids[3]),
        ("graph-region", ids[5]),
        ("graph-chance", ids[6]),
        ("graph-complex", ids[7]),
    ):
        graph = reader.drawings.edit_graph(node_id)
        assert graph is not None
        studio.shoot(name, studio.box(graph, pad=8))
        graph.reject()
        studio.settle()


@takes("symbols", "equation")
def take_maths(studio: Studio) -> None:
    studio.window.resize(1180, 1100)
    line_text = "The rate depends on "
    studio.add(studio.enzymes, line(line_text), studio.rows["What changes the rate"])
    reader = studio.open(studio.enzymes, edit=True)
    reader.note_view.edit(studio.rows[line_text])
    studio.settle()
    studio.key(Qt.Key.Key_End)
    assert reader.text_tools.open_symbol_picker()
    picker = reader.text_tools.symbol_picker
    assert picker is not None
    studio.settle()
    where = studio.box(picker)
    studio.shoot("symbols", where.adjusted(-180, -90, 160, 14), over=(picker,))
    picker.hide()
    studio.settle()
    reader.note_view.edit(studio.rows[line_text])
    assert reader.tools.insert_equation()
    studio.settle()
    studio.type("v = \\frac{V_{max} [S]}{K_m + [S]}")
    studio.settle(0.8)
    where = studio.box(studio.row(line_text))
    studio.shoot("equation", QRect(where.x() - 40, where.y() - 50, 800, 330))


@takes("study-eye")
def take_study(studio: Studio) -> None:
    reader = studio.open(studio.enzymes, edit=True)
    text = "The substrate binds at the active site"
    reader.note_view.edit(studio.rows[text], len(text) - 5)
    studio.settle()
    toolbar = reader.toolbar
    studio.click(toolbar.highlight_button)
    studio.settle()
    popover = toolbar.highlight_popover
    shown = studio.box(popover)
    eye = studio.box(toolbar.hide_button, pad=3)
    area = QRect(shown.x() - 260, 66, 760, 300)
    studio.shoot("study-eye", area, rings=(eye,), over=(popover,))
    popover.hide()


@takes("study")
def take_studying(studio: Studio) -> None:
    reader = studio.open(studio.enzymes)
    studio.click(reader.study_button)
    studio.settle()
    for answer in ("activation energy", "surface"):
        studio.type(answer)
        studio.key(Qt.Key.Key_Return)
        studio.settle(0.2)
    left = studio.box(reader.sidebar).right()
    studio.shoot("study", QRect(left, 0, 1180 - left, 420))


@takes("workshop", "card-make", "card-question", "card-answer")
def take_cards(studio: Studio) -> None:
    reader = studio.open(studio.enzymes)
    row = studio.row("Inhibitors")
    studio.repo.update_node(row.node_id, style=Style())  # not a card yet
    reader.reload_note()
    studio.settle()
    row = studio.row("Inhibitors")
    studio.click(row, QPoint(120, 14))
    menu = reader.note_view.menus.row_menu(row)
    where = studio.box(row)
    menu.popup(studio.window.mapToGlobal(QPoint(where.x() + 190, where.y() + 12)))
    studio.settle()
    item = studio.item(menu, "Make a flashcard")
    top = max(0, where.y() - 40)
    area = QRect(where.x() - 30, top, 800, studio.box(menu).bottom() + 14 - top)
    studio.shoot("card-make", area, rings=(item,), over=(menu,))
    menu.hide()
    shop = studio.workshop(WorkshopTool.FLASHCARDS)
    studio.shoot("workshop", QRect(0, 0, 1180, 330))
    studio.window.resize(1000, 690)
    studio.settle()
    studio.click(shop.review_button)
    studio.settle()
    studio.shoot("card-question", QRect(60, 0, 940, 690))
    studio.click(shop.review.show_button)
    studio.settle()
    studio.shoot("card-answer", QRect(60, 0, 940, 690))


@takes("card-box")
def take_card_box(studio: Studio) -> None:
    repo = studio.repo
    chemistry = repo.create_notebook("Organic Chemistry").id
    questions = {
        studio.biology: ("Osmosis", "Diffusion", "Ribosomes", "Chloroplasts", "Mitochondria"),
        chemistry: ("What is a nucleophile?", "SN1 or SN2?", "What is chirality?", "Isomers"),
    }
    made: list[int] = []
    for book, names in questions.items():
        trees = [heading(name, line("The answer"), card=True) for name in names]
        note = studio.write(book, "Terms", *trees)
        assert note
        made += [studio.rows[name] for name in names]
    now = datetime.now(UTC)
    ids = [studio.rows[t] for t in ("What an enzyme does", "What changes the rate", "Inhibitors")]
    days = (0, 1, 1, 2, 3, 3, 3, 5, 6, 9, 12, 16)
    for number, (node_id, day) in enumerate(zip([*ids, *made], days, strict=True)):
        then = now - timedelta(days=9)
        due = now + timedelta(days=day)
        memory = Memory(Phase.REVIEW, None, 4.0 + number * 3, 5.0, due, then, then, number % 3)
        repo.record_review(node_id, Grade.GOOD, memory)
    shop = studio.workshop(WorkshopTool.FLASHCARDS)
    studio.click(shop.box_button)
    studio.settle()
    studio.shoot("card-box", QRect(60, 0, 1120, 700))


@takes("board")
def take_board(studio: Studio) -> None:
    info = studio.repo.create_board(studio.biology, "Energy in the cell")
    cards = (
        Card(-1, 0, 0, source=studio.rows["Mitochondria"]),
        Card(-2, 330, -110, text="ATP"),
        Card(-3, 330, 110, text="Glucose"),
        Card(-4, 640, -110, source=studio.rows["Active transport"]),
        Card(-5, 640, 110, source=studio.rows["Chloroplasts"]),
    )
    board = Board("Energy in the cell", cards)
    for start, end, label in (
        (-1, -2, "make"),
        (-3, -1, "is used by"),
        (-2, -4, "powers"),
        (-5, -3, "make"),
    ):
        board = board.joined(start, end)
        board = board.with_line(Line(start, end, label, Arrow.TO))
    studio.repo.save_board(info.note_id, board)
    shop = studio.workshop(WorkshopTool.CONCEPT_MAPS)
    shop.open_board(info.note_id)
    studio.settle(0.6)
    top = studio.box(shop.tool_switch, pad=14).y()
    studio.shoot("board", QRect(60, top, 1120, 560))


@takes("graph")
def take_graph(studio: Studio) -> None:
    shop = studio.workshop(WorkshopTool.GRAPH_SKETCHER)
    page = shop.graph_page
    assert page is not None
    lines = (GraphLine("y = a x^2"), GraphLine("y = sin(x)", "green"), GraphLine("a = 0.5"))
    page.sketcher.start(Sketch(Graph(lines, View(-6, 6, -3, 6))))
    studio.settle(0.6)
    top = studio.box(shop.tool_switch, pad=14).y()
    studio.shoot("graph", QRect(60, top, 1120, 560))


@takes("versions", "export")
def take_versions(studio: Studio) -> None:
    now = datetime.now(UTC)
    for days, name in ((6, "Imported note"), (4, None), (3, "Before the test"), (1, None)):
        studio.repo.add_version(studio.enzymes, now=now - timedelta(days=days, hours=2), name=name)
    reader = studio.open(studio.enzymes)
    reader.versions.set_history_open(True)
    studio.settle()
    panel = studio.box(reader.history_panel)
    studio.shoot("versions", QRect(panel.right() - 800, 72, 806, 420))
    reader.versions.set_history_open(False)
    popup = reader.export.export_note(studio.enzymes)
    assert popup is not None
    studio.settle()
    popup.folder_label.set_path("C:/Notes")
    studio.shoot("export", studio.box(popup, pad=16))


@takes("styles")
def take_styles(studio: Studio) -> None:
    window = studio.window
    window.open_settings()
    studio.settle(2)
    screen = window.settings_screen
    assert screen is not None
    screen.show_category("appearance")
    studio.settle(1)
    studio.shoot("styles", QRect(360, 100, 820, 470))


def notemate_picture(path: Path) -> Path:
    """A small round friend, drawn here: nobody else's picture."""
    image = QImage(320, 300, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#7fb685"))
    body = QPainterPath()
    body.moveTo(160, 60)
    body.cubicTo(290, 60, 300, 200, 280, 280)
    body.cubicTo(270, 300, 50, 300, 40, 280)
    body.cubicTo(20, 200, 30, 60, 160, 60)
    painter.drawPath(body)
    leaf = QPainterPath()
    leaf.moveTo(160, 66)
    leaf.cubicTo(150, 20, 200, 0, 236, 10)
    leaf.cubicTo(226, 50, 200, 66, 160, 66)
    painter.setBrush(QColor("#4f8a5b"))
    painter.drawPath(leaf)
    painter.setBrush(QColor("#1d2a20"))
    for x in (115, 205):
        painter.drawEllipse(QPointF(x, 160), 11, 15)
    painter.setBrush(QColor("#e8a0a0"))
    for x in (80, 240):
        painter.drawEllipse(QPointF(x, 195), 17, 10)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#1d2a20"), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawArc(QRectF(135, 170, 50, 36), 200 * 16, 140 * 16)
    painter.end()
    if not image.save(str(path)):
        raise OSError(f"could not write {path}")
    return path


@takes("notemate")
def take_notemate(studio: Studio) -> None:
    source = notemate_picture(studio.folder / "friend.png")
    studio.prefs.set(store.NOTEMATE_FILE, NotemateFiles(studio.library).choose(source))
    studio.window.resize(1180, 560)
    studio.open(studio.enzymes)
    studio.settle(1)
    bottom = studio.window.height()  # it may not go as low as asked
    studio.shoot("notemate", QRect(300, bottom - 440, 880, 440))


def main() -> int:
    app = QApplication([])
    app.setFont(QFont("Segoe UI", 9))
    apply_theme(app, DARK)
    load_maths_fonts()
    QFont.insertSubstitution("monospace", "Consolas")  # off screen Qt picks an odd one
    motion.set_override(Motion.OFF)
    wanted = tuple(sys.argv[1:])
    for names, take in TAKES:
        if wanted and not any(name.startswith(wanted) for name in names):
            continue
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            studio = Studio(app, Path(folder), wanted)
            take(studio)
            studio.window.close()
            studio.conn.close()
    total = sum(p.stat().st_size for p in PICTURES_DIR.glob("*.webp"))
    print(f"All pictures: {total / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
