"""Study mode (task 6.17, ``set_study``): each hidden highlight is a blank, drawn covered,
right, wrong or revealed as the ``StudySession`` says (``core.study.display``). One
``BlankEditor`` sits over the covered blank being answered, and the block grows as it is
typed in; a click on a covered blank, or Tab from a row, puts it there. The eye at a
block's end shows the answer under the pointer, and a click on it reveals the blank.
After a check the next covered blank shown takes the keyboard; past the last one the
focus stays on the row. Tab and Shift+Tab go from blank to blank; blanks in collapsed
sections are skipped.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
)

from notes_helper.core.model import NodeType
from notes_helper.core.study import (
    Blank,
    BlankKey,
    StudySession,
    blanks,
    display,
    equation_blanks,
    note_blanks,
)
from notes_helper.ui.reader.blank_editor import BlankEditor
from notes_helper.ui.reader.equation_row import EquationRow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.view_part import ViewPart

if TYPE_CHECKING:
    from notes_helper.ui.reader.note_view import NoteView


class StudyBlanks(ViewPart):
    """The blanks of study mode, and the one being answered. It is the ``BlankHost``."""

    def __init__(self, view: NoteView) -> None:
        super().__init__(view)
        self._study: StudySession | None = None  # study mode (task 6.17)
        self.blank_keys: list[BlankKey] | None = None  # ``study_keys``, once per tree
        self._blank_editor = BlankEditor(self, self.view)

    @property
    def study(self) -> StudySession | None:
        return self._study

    @property
    def blank_editor(self) -> BlankEditor:
        return self._blank_editor

    def set_study(self, session: StudySession | None) -> None:
        """Study mode on with ``session`` (what happened to each blank), or off (None)."""
        self.release_blank()
        self.view.text_select.cancel()
        turned = (self._study is None) != (session is None)
        self._study = session
        if self.page.built:
            self._paint_study()
            if turned and self.view.links.backlinks:
                self.page.forget_heights()
                for row in self.page.by_id.values():
                    self.view.links.show_backlinks(row)
        self.view.study_changed.emit()

    def repaint_study(self) -> None:
        """Draw every blank again, after the session changed (Reset, Reveal all)."""
        self.release_blank()
        if self.page.built:
            self._paint_study()
        self.view.study_changed.emit()

    def study_keys(self) -> list[BlankKey]:
        """Every blank of the whole note, in reading order. Found once per tree shown
        (task 7.18: the reader asks several times as a note opens), except in edit mode,
        where typing changes the nodes in place."""
        if self.view.editing:
            return note_blanks(self.view.forest)
        if self.blank_keys is None:
            self.blank_keys = note_blanks(self.view.forest)
        return list(self.blank_keys)

    def _row_blanks(self, node_id: int) -> list[Blank]:
        """The blanks to type in of a row, made or not."""
        node = self.page.slots[node_id].item.node
        if node.type in (NodeType.TABLE, NodeType.IMAGE, NodeType.EQUATION) or not node.marks:
            return []
        return blanks(node.content, node.marks)

    def equation_study_keys(self) -> list[BlankKey]:
        """Study mode: every hidden equation (task 7.24), for Reveal all. Not typed into,
        so not in ``study_keys`` (or the count)."""
        return equation_blanks(self.view.forest)

    def paint_row_study(self, row: NodeRow) -> None:
        session = self._study
        if isinstance(row, EquationRow):
            covered = session is not None and session.state((row.node_id, 0)).covered
            row.set_covered(covered and bool(blanks(row.text, row.marks)))
            return
        spans = self._row_blanks(row.node_id) if session is not None else []
        if session is None or not spans:
            row.set_study(None)
            return
        states = [session.state((row.node_id, b.start)) for b in spans]
        row.set_study(display(row.text, spans, states, answer_length=session.answer_length))

    def _paint_study(self) -> None:
        with self.page.still():
            for row in self.page.by_id.values():
                self.paint_row_study(row)
        self.page.fill_view()

    def release_blank(self) -> None:
        self._blank_editor.finish(self.view)

    def _shown_blanks(self) -> list[tuple[int, BlankKey]]:
        """The blanks in rows shown, in reading order: (index in the row, key)."""
        return [
            (index, (node_id, blank.start))
            for node_id in self.page.shown
            for index, blank in enumerate(self._row_blanks(node_id))
        ]

    def _covered(self, key: BlankKey) -> bool:
        return self._study is not None and self._study.state(key).covered

    def focus_blank(self, key: BlankKey) -> bool:
        """Put the blank editor over covered blank ``key`` and the keyboard in it. False if
        it is not a covered blank shown."""
        session = self._study
        if session is None or not self._covered(key) or key[0] not in self.page.shown_at:
            return False
        starts = [blank.start for blank in self._row_blanks(key[0])]
        row = self.view.row(key[0]) if key[1] in starts else None
        if row is None:
            return False
        self.view.set_current(row)
        self.view.bring_row(row)
        self._blank_editor.start(row, starts.index(key[1]), key, session.state(key).typed)
        return True

    def _covered_after(self, key: BlankKey, *, forward: bool) -> BlankKey | None:
        keys = [k for _, k in self._shown_blanks()]
        if key not in keys:
            return None
        at = keys.index(key)
        later = keys[at + 1 :] if forward else list(reversed(keys[:at]))
        return next((k for k in later if self._covered(k)), None)

    def covered_from_row(self, row: NodeRow, *, forward: bool) -> BlankKey | None:
        """Tab from a row: the first covered blank in it or after it (Shift+Tab: the last
        before it)."""
        at = self.page.shown_at.get(row.node_id)
        if at is None:
            return None
        for node_id in self.page.shown[at:] if forward else reversed(self.page.shown[:at]):
            keys = [(node_id, b.start) for b in self._row_blanks(node_id)]
            for key in keys if forward else reversed(keys):
                if self._covered(key):
                    return key
        return None

    def first_covered_blank(self) -> BlankKey | None:
        """The first covered blank from the row in use (or the top of the page in view)."""
        row = self.view.current_row
        if row is None or not self.view.holds(row) or row.node_id in self.page.hidden:
            row = self.view.row_at_top()
        return self.covered_from_row(row, forward=True) if row is not None else None

    def _answered(self, key: BlankKey, *, move: bool) -> None:
        """A blank was checked (``move``: on to the next covered one) or revealed."""
        row = self.page.by_id.get(key[0])
        self.release_blank()
        if row is not None:
            self.paint_row_study(row)
            self.page.settle()
        self.view.study_changed.emit()
        following = self._covered_after(key, forward=True) if move else None
        if following is not None and self.focus_blank(following):
            return
        if row is not None:
            self.view.focus_row(row)

    def blank_typed(self, key: BlankKey, text: str) -> None:
        """The block grows (or shrinks) with what is typed, so all of it shows."""
        row = self.page.by_id.get(key[0])
        if self._study is None or row is None:
            return
        self._study.type(key, text)
        self.paint_row_study(row)  # the editor follows the block (``NodeRow.place_blank``)

    def blank_checked(self, key: BlankKey, text: str) -> None:
        """Enter in a blank: right or wrong, then on to the next covered blank. Enter with
        nothing typed only reveals the answer."""
        session, row = self._study, self.page.by_id.get(key[0])
        if session is None or row is None:
            return
        answer = row.text[
            key[1] : next(b.end for b in self._row_blanks(key[0]) if b.start == key[1])
        ]
        if text.strip():
            session.check(key, text, answer)
        else:
            session.reveal(key)
        self._answered(key, move=True)

    def blank_revealed(self, key: BlankKey) -> None:
        if self._study is not None:
            self._study.reveal(key)
            self._answered(key, move=False)

    def blank_tab(self, key: BlankKey, *, forward: bool) -> bool:
        """Tab or Shift+Tab in a blank: to the next or previous covered blank shown. At
        either end the editor stays where it is."""
        target = self._covered_after(key, forward=forward)
        return target is not None and self.focus_blank(target)

    def blank_peeked(self, row: NodeRow, focus_before: QWidget | None) -> None:
        """Peeking moves no focus: back into the blank being typed, or to the row or
        widget that had it (else it stays on the row pressed)."""
        key = self._blank_editor.key
        if focus_before is self._blank_editor and key is not None:
            self.focus_blank(key)
        elif focus_before is not None and focus_before.isVisible():
            focus_before.setFocus(Qt.FocusReason.OtherFocusReason)

    def blank_clicked(self, row: NodeRow, blank: int) -> None:
        spans = self._row_blanks(row.node_id)
        if 0 <= blank < len(spans):
            self.focus_blank((row.node_id, spans[blank].start))
