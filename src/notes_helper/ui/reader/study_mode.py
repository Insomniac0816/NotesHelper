"""Study mode (task 6.17): the Study toggle in the header, while reading, covers each hidden
highlight with a block to fill in (``NoteView.set_study``); Reset, Reveal all and the
"7 / 10 correct" count show beside it while it is on. It is not kept: editing, opening a
note (or a version) and Save turn it off, and nothing of the attempts is stored. Search
skips hidden text while it is on.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from PySide6.QtCore import (
    Slot,
)

from notes_helper.core.study import BlankKey, StudySession
from notes_helper.core.study import count_text as study_count_text
from notes_helper.core.study import short_count_text as short_study_count_text
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.reader_part import ReaderPart
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import (
    BlankLength,
)

if TYPE_CHECKING:
    from notes_helper.ui.reader.reader_screen import ReaderScreen

STUDY_TIP: Final = "Study: cover hidden highlights and fill them in"
NO_BLANKS_TIP: Final = "Study: hide highlights in edit mode (the eye in Highlight) to make blanks"


class StudyMode(ReaderPart):
    """Starts, resets and ends a study session, and shows its count."""

    def __init__(self, reader: ReaderScreen) -> None:
        super().__init__(reader)
        self._round_open = False  # study mode: a blank is still covered (task 8.22)

    @property
    def studying(self) -> bool:
        return self.reader.note_view.blanks.study is not None

    def _can_study(self) -> bool:
        return (
            self.reader.note is not None
            and self.reader.editor is None
            and self.reader.pdf.effective_pdf_mode() is not PdfMode.PDF
            and bool(
                self.reader.note_view.blanks.study_keys()
                or self.reader.note_view.blanks.equation_study_keys()
            )
        )

    def set_study_mode(self, on: bool) -> bool:
        """The Study toggle: cover the hidden highlights to fill them in, or show them as
        ordinary highlights again. The keyboard goes to the first covered blank from the
        row in use, or stays on the note. False if study mode cannot start."""
        if popup_open(self.reader) or (on and not self._can_study()):
            self.show_study()
            return False
        if on:
            self.reader.marker.stop_keeping()
        if on != self.studying:
            self.reader.note_view.blanks.set_study(self._new_study_session() if on else None)
            self.reader.finder.refresh_search()
        self.show_study()
        if not on or not self._focus_first_blank():
            self.reader.focus_note()
        return True

    def _new_study_session(self) -> StudySession:
        prefs = self.reader.prefs
        return StudySession(
            typos=prefs.get(store.STUDY_TYPOS),
            answer_length=prefs.get(store.BLANK_LENGTH) is BlankLength.ANSWER,
        )

    def apply_study_settings(self) -> None:
        """Blank length and Accept one typo changed in Settings: a study session on now
        follows them (its attempts kept)."""
        session = self.reader.note_view.blanks.study
        if session is None:
            return
        fresh = self._new_study_session()
        session.typos, session.answer_length = fresh.typos, fresh.answer_length
        self.reader.note_view.blanks.repaint_study()

    def _focus_first_blank(self) -> bool:
        key = self.reader.note_view.blanks.first_covered_blank()
        if key is None:
            key = next(
                (k for k in self.reader.note_view.blanks.study_keys() if self._covered(k)), None
            )
        return key is not None and self.reader.note_view.blanks.focus_blank(key)

    def _covered(self, key: BlankKey) -> bool:
        session = self.reader.note_view.blanks.study
        return session is not None and session.state(key).covered

    def reset_study(self) -> bool:
        """Reset: every blank covered again, every attempt forgotten."""
        session = self.reader.note_view.blanks.study
        if session is None or popup_open(self.reader):
            return False
        session.reset()
        self.reader.note_view.blanks.repaint_study()
        if not self._focus_first_blank():
            self.reader.focus_note()
        return True

    def reveal_all_blanks(self) -> bool:
        """Reveal all: every covered blank shows its answer (answered ones stay so)."""
        session = self.reader.note_view.blanks.study
        if session is None or popup_open(self.reader):
            return False
        view = self.reader.note_view
        session.reveal_all([*view.blanks.study_keys(), *view.blanks.equation_study_keys()])
        self._round_open = False  # given up, not finished: no Happy (task 8.22)
        view.blanks.repaint_study()
        self.reader.focus_note()
        return True

    @Slot()
    def show_study(self) -> None:
        on = self.studying
        reading = self.reader.editor is None and self.reader.note is not None
        self.reader.header.want(self.reader.study_button, reading)
        self.reader.study_button.setEnabled(on or self._can_study())
        self.reader.study_button.setChecked(on)
        self.reader.study_button.setToolTip(STUDY_TIP if on or self._can_study() else NO_BLANKS_TIP)
        for widget in (
            self.reader.reset_study_button,
            self.reader.reveal_all_button,
            self.reader.study_count,
        ):
            self.reader.header.want(widget, on and reading)
        session = self.reader.note_view.blanks.study
        self._follow_round(session)
        if session is not None:
            keys = self.reader.note_view.blanks.study_keys()
            correct = session.correct(keys)
            self.reader.study_count.set_texts(
                study_count_text(correct, len(keys)), short_study_count_text(correct, len(keys))
            )

    def _follow_round(self, session: StudySession | None) -> None:
        """A study round is finished when its last covered blank is answered or
        revealed by itself (Reveal all gives up instead): ``study_round_finished``."""
        covered = session is not None and any(
            session.state(key).covered
            for key in (
                *self.reader.note_view.blanks.study_keys(),
                *self.reader.note_view.blanks.equation_study_keys(),
            )
        )
        if session is not None and self._round_open and not covered:
            self.reader.study_round_finished.emit()
        self._round_open = covered
