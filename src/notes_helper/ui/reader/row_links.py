"""Links between notes (task 9.9): a click on a link while reading, Ctrl/Cmd+click while editing,
or ``follow_from_row`` (a key) asks the reader to go there (``note_link_followed``). A row that
others link to has a chip under it with the list of them (``BacklinksPanel``). What each link
leads to, and what links here, the reader says with ``set_links``.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from contextlib import nullcontext
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QMenu,
    QToolTip,
)

from notes_helper.core import marks
from notes_helper.core.links import (
    BROKEN_TEXT,
    Backlink,
    LinkTarget,
    place_name,
    targets_of,
)
from notes_helper.ui.reader.backlinks import BacklinksPanel
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.row_look import (
    EDIT_PAD_X,
)
from notes_helper.ui.reader.view_part import ViewPart
from notes_helper.ui.themed import set_icon

if TYPE_CHECKING:
    from notes_helper.ui.reader.note_view import NoteView


class RowLinks(ViewPart):
    """The note's links, and the chips that list what links to its rows."""

    def __init__(self, view: NoteView) -> None:
        super().__init__(view)
        # Links between notes (task 9.9): the rows that links lead to, by id (one that is not
        # here is gone; None: links do nothing on this page), and the links to this note's rows.
        self._link_targets: Mapping[int, LinkTarget] | None = None
        self.backlinks: Mapping[int, tuple[Backlink, ...]] = {}
        self._link_place = (0, 0)  # the open note and its notebook
        self._open_backlinks: set[int] = set()  # the rows whose list is open

    def preset_links(
        self,
        note_id: int,
        notebook_id: int,
        targets: Mapping[int, LinkTarget],
        backlinks: Mapping[int, tuple[Backlink, ...]],
    ) -> None:
        """``set_links`` for the note that ``set_note`` is about to show."""
        if self._link_place[0] != note_id:
            self._open_backlinks.clear()
        self._link_place = (note_id, notebook_id)
        self._link_targets, self.backlinks = targets, backlinks

    def set_links(
        self,
        targets: Mapping[int, LinkTarget],
        backlinks: Mapping[int, tuple[Backlink, ...]],
    ) -> None:
        """What the note's links lead to, and what links to its rows, changed: draw again only
        the rows that show it."""
        was, before = self._link_targets, self.backlinks
        if targets == was and backlinks == before:
            return
        self._link_targets, self.backlinks = targets, backlinks
        turned = (was.keys() ^ targets.keys()) if was is not None else targets.keys()
        rooms = before.keys() ^ backlinks.keys()
        for node_id in rooms:
            self.page.heights.pop(node_id, None)
        with self.page.still(), self.page.one_layout() if rooms else nullcontext():
            for row in self.page.by_id.values():
                if turned and not turned.isdisjoint(targets_of(row.marks)):
                    row.restyle()
                self.show_backlinks(row)
            if rooms:
                self.page.measure_fillers()
        if (
            turned
            and self.view.typing.editor is not None
            and self.view.typing.editing_row is not None
        ):
            self.view.typing.editor.restyle_links()
        self.view.typing.sync_editor()

    def show_backlinks(self, row: NodeRow) -> None:
        """The chip of links to ``row`` under it, if there are any. Not in study mode: the list
        could show what a blank hides."""
        links = self.backlinks.get(row.node_id, ()) if self.view.blanks.study is None else ()
        panel = row.panel
        if panel is not None and not isinstance(panel, BacklinksPanel):
            return  # the equation editor: it gives the room back
        if not links:
            if panel is not None:
                if panel.isAncestorOf(QApplication.focusWidget() or self.view):
                    row.setFocus(Qt.FocusReason.OtherFocusReason)
                row.set_panel(None)
                panel.hide()
                panel.deleteLater()
            return
        if panel is not None:
            panel.set_links(links)
            return
        node_id = row.node_id
        made = BacklinksPanel(
            links,
            self._link_place[1],
            open_=node_id in self._open_backlinks,
            inset=EDIT_PAD_X if self.view.editing else 0,
        )
        made.chosen.connect(lambda link: self.view.note_link_followed.emit(node_id, link.node_id))
        made.opened.connect(lambda open_: self._backlinks_opened(node_id, open_))
        made.resized.connect(lambda: self._backlinks_resized(node_id))
        made.left.connect(lambda: self._leave_backlinks(node_id))
        row.set_panel(made)

    def _backlinks_opened(self, node_id: int, open_: bool) -> None:
        (self._open_backlinks.add if open_ else self._open_backlinks.discard)(node_id)
        row = self.page.by_id.get(node_id)
        if open_ and row is not None and row.panel is not None:
            self.view.ensureWidgetVisible(row.panel, 0, 24)

    def _backlinks_resized(self, node_id: int) -> None:
        row = self.page.by_id.get(node_id)
        if row is not None and not self.page.arranging:
            row.updateGeometry()
            self.page.settle()
            row.place_panel()

    def _leave_backlinks(self, node_id: int) -> None:
        row = self.page.by_id.get(node_id)
        if row is not None:
            self.view.focus_row(row)

    def link_broken(self, target: int) -> bool:
        """RowHost: whether the row a link leads to is gone."""
        return self._link_targets is not None and target not in self._link_targets

    def link_tip(self, target: int) -> str:
        """RowHost: where a link goes; "" while links do nothing (highlighting goes on)."""
        targets = self._link_targets
        if targets is None or self.view.text_select.pen is not None:
            return ""
        found = targets.get(target)
        if found is None:
            return BROKEN_TEXT
        here = found.note_id == self._link_place[0]
        place = place_name(found.notebook, found.note)
        if not self.view.editing:
            return "In this note" if here else place
        key = "Cmd" if sys.platform == "darwin" else "Ctrl"
        return f"{f'{found.title}, in this note' if here else place}. {key}+click to open"

    def follow_link(self, row: NodeRow, target: int) -> bool:
        """RowHost: a link of ``row`` was clicked."""
        targets = self._link_targets
        if targets is None or target not in targets or self.view.text_select.pen is not None:
            return False
        self.view.note_link_followed.emit(row.node_id, target)
        return True

    def links_of(self, row: NodeRow) -> list[LinkTarget]:
        """The rows that the links of ``row`` lead to, in the order of the text."""
        targets = self._link_targets or {}
        found = dict.fromkeys(target for _, _, target in marks.link_marks(row.marks))
        return [targets[target] for target in found if target in targets]

    def follow_from_row(self) -> bool:
        """The key: follow the link at the cursor, or the only one of the row in use. With
        several a short menu asks which. A row with no link opens the list of links to it."""
        node_id = self.view.focused_node()
        row = self.view.row(node_id) if node_id is not None and self.view.has(node_id) else None
        if row is None or self._link_targets is None:
            return False
        editor = self.view.typing.editor
        if self.view.typing.editing_row is row and editor is not None and editor.hasFocus():
            at = editor.link_at_cursor()
            if at is not None and self.follow_link(row, at):
                return True
        found = self.links_of(row)
        if len(found) == 1:
            return self.follow_link(row, found[0].node_id)
        if found:
            menu = QMenu(self.view)
            menu.setObjectName("noteLinks")
            self.note_link_entries(menu, row, found)
            menu.setActiveAction(menu.actions()[0])
            menu.exec(row.mapToGlobal(row.editor_rect().bottomLeft().toPoint()))
            menu.deleteLater()
            return True
        if isinstance(row.panel, BacklinksPanel):
            row.panel.toggle()
            return True
        if any(self.link_broken(target) for target in targets_of(row.marks)):
            place = row.mapToGlobal(row.editor_rect().bottomLeft().toPoint())
            QToolTip.showText(place, BROKEN_TEXT, row)
        return False

    def note_link_entries(self, menu: QMenu, row: NodeRow, found: list[LinkTarget]) -> None:
        for target in found:
            title = target.title.replace("&", "&&")
            action = menu.addAction(f"Go to “{title}”")
            action.setObjectName("followLink")
            set_icon(action, "link", "text")
            action.triggered.connect(lambda _=False, to=target.node_id: self.follow_link(row, to))
