"""Import review screen: the tree beside the original page, the items the import left out
with a Restore button each, and Save note or Back.

Nothing is saved until the student chooses Save note: the draft lives in memory and in
its staging folder. Back throws it away. Saving runs on a worker thread.

In a batch of PDFs (task 7.11) the screen says which file it is ("File 2 of 5") and Back
becomes Skip: this file is not saved, and the next one comes up for review.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QModelIndex, Qt, Signal, Slot
from PySide6.QtGui import (
    QFont,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.model import NodeType
from notes_helper.core.source_file import is_pdf
from notes_helper.core.table import Table
from notes_helper.importer.build import DraftNode
from notes_helper.importer.items import Image, Item, Page, Removed, RemovedReason
from notes_helper.importer.pipeline import ImportOutcome, save_draft
from notes_helper.ui.help.tips import TipBanner
from notes_helper.ui.library.import_screen import progress_text
from notes_helper.ui.library.import_worker import (
    PendingImport,
    SaveFunction,
    WorkerRunner,
    save_task,
)
from notes_helper.ui.page_view import NO_PAGE_MESSAGE, PageImages, PageView
from notes_helper.ui.shortcuts import bind, set_tip

REASON_LABELS: Final[dict[RemovedReason, str]] = {
    "hidden_text": "Hidden text",
    "hidden_image": "Covered picture",
    "decorative_image": "Decoration",
    "watermark": "Watermark",
    "header": "Header",
    "footer": "Footer",
    "page_number": "Page number",
    "repeated_image": "Repeated picture",
    "table_of_contents": "Table of contents",
    "scanned_page": "Scanned page",
    "uncertain_text": "Unclear text",
    "speaker_notes": "Speaker notes",
    "unsupported": "Can't be shown",
}
REASON_HELP: Final[dict[RemovedReason, str]] = {
    "hidden_text": "Text you cannot see on the page: invisible, or covered by a picture.",
    "hidden_image": "A picture covered by another picture drawn on top of it.",
    "decorative_image": "An icon, bullet, line, fill or a panel behind text.",
    "watermark": "Text repeated on many pages that is see-through, turned, or a credit line.",
    "header": "Text repeated at the top of many pages.",
    "footer": "Text repeated at the bottom of many pages.",
    "page_number": "The page's number in its margin.",
    "repeated_image": "The same picture in the same place on many pages, such as a logo.",
    "table_of_contents": "A contents, outline or agenda page. Search finds topics instead.",
    "scanned_page": "The picture of a page whose text was read from it.",
    "uncertain_text": "Text in a picture that is unclear, very small, or on something in a photo.",
    "speaker_notes": "The notes written under a slide.",
    "unsupported": "A kind of chart, or a picture in a format, that this app can't show. Restoring "
    "it adds a line with its name.",
}
RESTORE_LABEL: Final = "Restore"
REMOVE_AGAIN_LABEL: Final = "Remove again"
SAVE_CANCELLED_MESSAGE: Final = "Saving cancelled. Nothing was saved."
SUMMARY_MAX_CHARS: Final = 80
_NODE_ROLE: Final = Qt.ItemDataRole.UserRole


SKIP_TEXT: Final = "Skip"
SKIP_TIP: Final = "Leave this file without saving it, and review the next one"


def batch_text(pending: PendingImport) -> str:
    """Which file of a batch this review is, or nothing outside a batch."""
    if not pending.in_batch:
        return ""
    return f"File {pending.position} of {pending.count}: {pending.draft.path.name}"


def reason_label(removed: Removed) -> str:
    return REASON_LABELS[removed.reason]


def removed_summary(removed: Removed) -> str:
    """What the item was, in one short line."""
    item = removed.item
    if isinstance(item, Image):
        w, h = item.box[2] - item.box[0], item.box[3] - item.box[1]
        text = item.caption or "Picture"
        if w > 0 and h > 0:
            text = f"Picture, {w:.0f} \u00d7 {h:.0f} pt"  # x as a multiplication sign
    else:
        text = " ".join(item.text.split())
        if len(text) > SUMMARY_MAX_CHARS:
            text = text[: SUMMARY_MAX_CHARS - 1].rstrip() + "…"
    if removed.parts:
        more = len(removed.parts)
        text += f" (and {more} more {'item' if more == 1 else 'items'})"
    return text


def node_label(node: DraftNode) -> str:
    if node.type == NodeType.IMAGE:
        if node.graph is not None:
            return f"Chart: {node.content}" if node.content else "Chart"
        return node.content or "Picture"
    if node.type == NodeType.TABLE:
        return "Table: " + " ".join(Table.from_json(node.content).cell_text().split())
    return node.content


def page_label(node: DraftNode) -> str:
    first, last = node.page_range
    return str(first) if first == last else f"{first}\u2013{last}"  # an en dash


def left_out_text(count: int) -> str:
    if count == 0:
        return "Nothing left out"
    return "1 item left out" if count == 1 else f"{count} items left out"


class RemovedRow(QFrame):
    """One left-out item: its page and reason (click to show it on the page), a Restore or
    Remove again button, and its text underneath. ``place`` is what its page is called:
    "Page", "Slide", or nothing for a Word file. Only a PDF's pages can be shown (``drawn``)."""

    def __init__(
        self,
        removed: Removed,
        parent: QWidget | None = None,
        *,
        place: str = "Page",
        drawn: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setProperty("role", "removedRow")
        self.removed = removed
        where = f"{place} {removed.page} · " if place else ""
        self.show_button = QPushButton(f"{where}{reason_label(removed)}")
        self.show_button.setProperty("role", "removedItem")
        self.show_button.setToolTip(
            REASON_HELP[removed.reason] + (" Click to show it on the page." if drawn else "")
        )
        self.show_button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.action_button = QPushButton(RESTORE_LABEL)
        self.summary_label = QLabel(removed_summary(removed))
        self.summary_label.setProperty("role", "muted")
        self.summary_label.setWordWrap(True)
        self.summary_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top = QHBoxLayout()
        top.addWidget(self.show_button, 1)
        top.addWidget(self.action_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(2)
        layout.addLayout(top)
        layout.addWidget(self.summary_label)

    def set_state(self, *, restored: bool, can_remove_again: bool, busy: bool) -> None:
        self.setProperty("restored", restored)
        self.style().unpolish(self)
        self.style().polish(self)
        self.action_button.setText(REMOVE_AGAIN_LABEL if restored else RESTORE_LABEL)
        self.action_button.setEnabled(not busy and (not restored or can_remove_again))
        tip = (
            "Take it out of the notes again"
            if restored
            else "Put it back in the notes, where it was"
        )
        self.action_button.setToolTip(tip)


class ReviewScreen(QWidget):
    """Review an imported PDF before it becomes a note.

    ``saved`` (with the ``ImportOutcome``) once the note is saved; ``closed`` when the
    student goes back, after the draft is thrown away. Call ``shutdown()`` before the
    screen goes away otherwise: it stops a running save and throws the draft away.
    """

    saved = Signal(object)  # ImportOutcome
    closed = Signal()

    def __init__(
        self,
        pending: PendingImport,
        db_path: Path,
        library_dir: Path,
        parent: QWidget | None = None,
        *,
        save_fn: SaveFunction = save_draft,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("reviewScreen")
        self._pending = pending
        self._review = pending.draft.review
        self._db_path = db_path
        self._library_dir = library_dir
        self._save_fn = save_fn
        self._disposed = False
        self._pages: dict[int, Page] = {page.number: page for page in self._review.pages}
        # A PDF moved or deleted since it was read gives a review without the pages. Slides
        # and Word files (task 8.5) have none: the app cannot draw them.
        draft = pending.draft
        self._drawn = is_pdf(draft.path)
        self._numbered = draft.pages > 0  # a Word file has no page numbers either
        self._unit = "page" if self._drawn else "slide"
        self._page_images = PageImages(draft.path if self._drawn else None)
        self._page = 1
        self._focus: tuple[Item, ...] = ()
        self._focus_is_removed = False
        self._nodes: list[DraftNode] = []  # by the index stored on each tree item
        self._rows: dict[int, RemovedRow] = {}  # by id() of the removed item
        self._runner = WorkerRunner(self)
        self._runner.progressed.connect(self._on_progress)
        self._runner.succeeded.connect(self._on_saved)
        self._runner.failed.connect(self._on_failed)
        self._runner.cancelled.connect(self._on_cancelled)
        self._runner.finished.connect(self._on_finished)

        title = QLabel(f"Review “{pending.draft.title}”")
        title.setProperty("role", "title")
        title.setWordWrap(True)
        self.batch_label = QLabel(batch_text(pending))
        self.batch_label.setObjectName("reviewBatch")
        self.batch_label.setProperty("role", "muted")
        if not pending.in_batch:  # only ever hidden here: shown with no parent, it is a window
            self.batch_label.hide()
        self.summary_label = QLabel()
        self.summary_label.setProperty("role", "muted")

        # The tree
        self.tree = QTreeWidget()
        self.tree.setObjectName("reviewTree")
        self.tree.setHeaderLabels(["Outline", "Page"])
        self.tree.setHeaderHidden(True)  # the panel is titled; pages are on the right
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setWordWrap(True)
        self.tree.currentItemChanged.connect(self._on_node_selected)
        tree_panel = self._panel("Outline", self.tree)

        # The original page
        self.page_view = PageView()
        self.prev_button = QPushButton("Previous")
        self.prev_button.setToolTip("Show the page before")
        self.prev_button.clicked.connect(lambda: self.show_page(self._page - 1))
        self.next_button = QPushButton("Next")
        self.next_button.setToolTip("Show the page after")
        self.next_button.clicked.connect(lambda: self.show_page(self._page + 1))
        self.page_label = QLabel()
        self.page_label.setProperty("role", "muted")
        self.page_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav = QHBoxLayout()
        nav.addWidget(self.prev_button)
        nav.addWidget(self.page_label, 1)
        nav.addWidget(self.next_button)
        page_box = QWidget()
        page_layout = QVBoxLayout(page_box)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.addLayout(nav)
        page_layout.addWidget(self.page_view, 1)
        page_panel = self._panel("Original page", page_box)
        if not self._drawn:
            page_panel.hide()

        # Left out
        self.removed_title = QLabel()
        self.removed_title.setProperty("role", "panelTitle")
        hint = QLabel("Restore anything that belongs in your notes.")
        hint.setProperty("role", "muted")
        hint.setWordWrap(True)
        self._removed_list = QWidget()
        self._removed_list.setObjectName("removedList")
        self._removed_layout = QVBoxLayout(self._removed_list)
        self._removed_layout.setContentsMargins(0, 0, 0, 0)
        self._removed_layout.setSpacing(6)
        self._removed_layout.addStretch()
        self.removed_scroll = QScrollArea()
        self.removed_scroll.setWidgetResizable(True)
        self.removed_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.removed_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.removed_scroll.setWidget(self._removed_list)
        removed_panel = QFrame()
        removed_panel.setProperty("role", "panel")
        removed_panel.setMinimumWidth(260)
        removed_layout = QVBoxLayout(removed_panel)
        removed_layout.setContentsMargins(12, 12, 12, 12)
        removed_layout.addWidget(self.removed_title)
        removed_layout.addWidget(hint)
        self.tip_banner = TipBanner()  # a one-time tip (task 5.3), shown by the window
        removed_layout.addWidget(self.tip_banner)
        removed_layout.addWidget(self.removed_scroll, 1)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        for panel in (tree_panel, page_panel, removed_panel):
            splitter.addWidget(panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 4)
        splitter.setStretchFactor(2, 2)
        splitter.setSizes([360, 520, 320])

        # Saving
        self.status_label = QLabel()
        self.status_label.setObjectName("reviewStatus")
        self.status_label.setWordWrap(True)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        self.stage_label = QLabel()
        self.stage_label.setProperty("role", "muted")
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setProperty("role", "danger")
        self.cancel_button.setToolTip("Stop saving. Nothing is kept, and you stay here.")
        self.cancel_button.clicked.connect(self.cancel_save)
        self.back_button = QPushButton(SKIP_TEXT if pending.in_batch else "Back")
        self.back_button.setToolTip(
            SKIP_TIP if pending.in_batch else "Leave without saving the note"
        )
        self.back_button.clicked.connect(self.go_back)
        self.save_button = QPushButton("Save note")
        self.save_button.setProperty("role", "primary")
        book = pending.notebook_name.replace("{", "{{").replace("}", "}}")  # a template
        set_tip(self.save_button, "save", f"Save it to {book} ({{keys}})")
        self.save_button.clicked.connect(self.save)
        self.save_shortcut = bind(self, "save", self.save)  # Ctrl/Cmd+S
        bottom = QHBoxLayout()
        bottom.addWidget(self.status_label, 1)
        bottom.addWidget(self.stage_label)
        bottom.addWidget(self.progress_bar)
        bottom.addWidget(self.cancel_button)
        bottom.addSpacing(16)
        bottom.addWidget(self.back_button)
        bottom.addWidget(self.save_button)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.setSpacing(12)
        outer.addWidget(self.batch_label)
        outer.addWidget(title)
        outer.addWidget(self.summary_label)
        outer.addWidget(splitter, 1)
        outer.addLayout(bottom)

        self._fill_tree()
        self._fill_removed()
        self._show_progress(False)
        self._set_status("", error=False)
        first = self.tree.topLevelItem(0)
        if first is not None:
            self.tree.setCurrentItem(first)
        self._update_controls()

    # Public API

    @property
    def pending(self) -> PendingImport:
        return self._pending

    @property
    def current_page(self) -> int:
        return self._page

    def is_saving(self) -> bool:
        return self._runner.busy

    def rows(self) -> list[RemovedRow]:
        """The left-out rows, in order."""
        return [self._rows[id(r.item)] for r in self._review.removed]

    def node_items(self) -> list[tuple[QTreeWidgetItem, DraftNode]]:
        """Every tree item and its node, depth first."""
        found: list[tuple[QTreeWidgetItem, DraftNode]] = []

        def walk(item: QTreeWidgetItem) -> None:
            found.append((item, self._nodes[item.data(0, _NODE_ROLE)]))
            for i in range(item.childCount()):
                child = item.child(i)
                if child is not None:
                    walk(child)

        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            if top is not None:
                walk(top)
        return found

    def show_page(self, number: int) -> None:
        """Show page ``number`` with its left-out items outlined; keep the focus on it."""
        if number not in self._pages:
            return
        self._page = number
        page = self._pages[number]
        left_out = [item.box for r in self._review.left_out if r.page == number for item in r.items]
        focus = [item.box for item in self._focus if item.page == number]
        image = self._page_images.image(number)
        self.page_view.show_page(
            image,
            (page.width, page.height),
            left_out=left_out,
            focus=focus,
            focus_is_removed=self._focus_is_removed,
            message="" if image is not None else NO_PAGE_MESSAGE,
        )
        self.page_label.setText(f"Page {number} of {len(self._pages)}")
        self.prev_button.setEnabled(number - 1 in self._pages)
        self.next_button.setEnabled(number + 1 in self._pages)

    def show_removed(self, removed: Removed) -> None:
        """Show the item on its page; once restored, select the node holding it."""
        if self._review.is_restored(removed):
            node = self._review.node_for(removed.item)
            if node is not None:
                self._select_node(node)
                return
        self._focus, self._focus_is_removed = removed.items, True
        self.tree.setCurrentIndex(QModelIndex())  # no node in focus
        self.show_page(removed.page)

    def toggle(self, removed: Removed) -> None:
        """Restore ``removed``, or take it out again."""
        if self.is_saving() or self._disposed:
            return
        if self._review.is_restored(removed):
            if not self._review.can_remove_again(removed):
                return
            self._review.remove_again(removed)
            self._fill_tree()
            self._fill_removed()
            self._focus, self._focus_is_removed = removed.items, True
            self.show_page(removed.page)
        else:
            node = self._review.restore(removed)
            self._fill_tree()
            self._fill_removed()
            if node is not None:
                self._select_node(node)
            else:
                self.show_page(removed.page)

    @Slot()
    def save(self) -> None:
        if self.is_saving() or self._disposed:
            return
        draft = self._pending.draft
        self._set_status("", error=False)
        self.progress_bar.setValue(0)
        self.stage_label.setText("Saving")
        self.cancel_button.setEnabled(True)
        self._show_progress(True)
        self._runner.start(
            save_task(
                draft, self._pending.notebook, self._db_path, self._library_dir, self._save_fn
            )
        )
        self._update_controls()

    @Slot()
    def cancel_save(self) -> None:
        if not self.is_saving():
            return
        self._runner.cancel()
        self.cancel_button.setEnabled(False)
        self.stage_label.setText("Cancelling…")

    @Slot()
    def go_back(self) -> None:
        """Throw the draft away and leave."""
        if self.is_saving():
            return
        self._dispose()
        self._update_controls()
        self.closed.emit()

    def shutdown(self) -> None:
        """Stop a running save (it rolls back) and throw the draft away."""
        self._runner.shutdown()
        self._dispose()

    # Worker signals

    @Slot(str, int, int)
    def _on_progress(self, stage: str, done: int, total: int) -> None:
        if self._runner.cancel_requested:
            return
        self.progress_bar.setValue(round(100 * done / total) if total else 0)
        self.stage_label.setText(progress_text(stage, done, total))

    @Slot(object)
    def _on_saved(self, outcome: ImportOutcome) -> None:
        self.progress_bar.setValue(100)
        self._dispose()
        self.saved.emit(outcome)

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self._set_status(message, error=True)

    @Slot()
    def _on_cancelled(self) -> None:
        self._set_status(SAVE_CANCELLED_MESSAGE, error=False)

    @Slot()
    def _on_finished(self) -> None:
        self._show_progress(False)
        self._update_controls()

    # Helpers

    def _panel(self, heading: str, content: QWidget) -> QFrame:
        panel = QFrame()
        panel.setProperty("role", "panel")
        label = QLabel(heading)
        label.setProperty("role", "panelTitle")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.addWidget(label)
        layout.addWidget(content, 1)
        return panel

    def _fill_tree(self) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        self._nodes = []

        def add(node: DraftNode) -> QTreeWidgetItem:
            item = QTreeWidgetItem([node_label(node), page_label(node)])
            item.setData(0, _NODE_ROLE, len(self._nodes))
            self._nodes.append(node)
            item.setToolTip(0, f"{node.type.value.capitalize()}: {node_label(node)}")
            if self._numbered:
                item.setToolTip(1, f"{self._unit.capitalize()} {page_label(node)}")
            else:
                item.setText(1, "")
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            if node.type in (NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK):
                font = QFont(item.font(0))
                font.setBold(True)
                item.setFont(0, font)
            for child in node.children:
                item.addChild(add(child))
            return item

        self.tree.addTopLevelItems([add(top) for top in self._review.nodes])
        self.tree.expandAll()
        self.tree.blockSignals(False)
        self._update_summary()

    def _fill_removed(self) -> None:
        """Make a row for each left-out item (once), and bring every row up to date."""
        removed = self._review.removed
        if [id(r.item) for r in removed] != list(self._rows):
            scroll = self.removed_scroll.verticalScrollBar().value()
            for row in self._rows.values():
                self._removed_layout.removeWidget(row)
                row.deleteLater()
            self._rows = {}
            for index, r in enumerate(removed):
                place = self._unit.capitalize() if self._numbered else ""
                row = RemovedRow(r, place=place, drawn=self._drawn)
                row.show_button.clicked.connect(lambda _=False, r=r: self.show_removed(r))
                row.action_button.clicked.connect(lambda _=False, r=r: self.toggle(r))
                self._removed_layout.insertWidget(index, row)
                self._rows[id(r.item)] = row
            self.removed_scroll.verticalScrollBar().setValue(scroll)
        busy = self.is_saving() or self._disposed
        for r in removed:
            self._rows[id(r.item)].set_state(
                restored=self._review.is_restored(r),
                can_remove_again=self._review.can_remove_again(r),
                busy=busy,
            )
        self.removed_title.setText(f"Left out ({len(self._review.left_out)})")
        self._update_summary()

    def _update_summary(self) -> None:
        pages = self._pending.draft.pages
        count = f"{pages} {self._unit}{'' if pages == 1 else 's'} · " if self._numbered else ""
        self.summary_label.setText(
            f"{count}{left_out_text(len(self._review.left_out))} · "
            f"saving into {self._pending.notebook_name}. "
            "Nothing is saved until you choose Save note."
        )

    def _select_node(self, node: DraftNode) -> None:
        for item, found in self.node_items():
            if found is node:
                self.tree.setCurrentItem(item)
                self.tree.scrollToItem(item)
                return

    @Slot(object, object)
    def _on_node_selected(self, current: QTreeWidgetItem | None, _: object) -> None:
        if current is None:
            return
        node = self._nodes[current.data(0, _NODE_ROLE)]
        self._focus, self._focus_is_removed = node.sources, False
        self.show_page(node.source_page)

    def _dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        self._pending.draft.discard()
        self._page_images.close()

    def _show_progress(self, visible: bool) -> None:
        for widget in (self.progress_bar, self.cancel_button, self.stage_label):
            widget.setVisible(visible)

    def _set_status(self, text: str, *, error: bool) -> None:
        self.status_label.setText(text)
        self.status_label.setProperty("role", "error" if error else "")
        self.status_label.style().unpolish(self.status_label)
        self.status_label.style().polish(self.status_label)

    def _update_controls(self) -> None:
        busy = self.is_saving()
        self.save_button.setEnabled(not busy and not self._disposed)
        self.back_button.setEnabled(not busy)
        self._fill_removed()
