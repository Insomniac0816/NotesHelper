"""A review or a drill of flashcards (task 8.8, ``docs/design/Workshop — Flashcards.svg``):
one card at a time, its question, then its answer with the four grades, and what came of it at
the end.

- Space or Enter shows the answer and never grades, so pressing it twice does no harm; 1 to 4
  grade; Ctrl/Cmd+Z takes the last grade back; O opens the row in its note; Esc ends the
  review. Every key works wherever the focus is on the page.
- The rules (Settings > Flashcards) are read again for every card, so a change made while a
  review waits counts from the next grade.
- Each grade is stored as it is given, so nothing is lost by leaving. A card drilled only for
  practice says so, shows no dates and stores nothing (``core.flashcards.Session``).
- The answer is drawn as in the note (a ``NoteView``), read again every time a card shows.
- "Open in note" leaves the review waiting (``open_requested``); ``resume`` goes on with it,
  without the cards whose rows went meanwhile.

The screen puts ``bar`` where its tool switch is, and the two buttons in its header.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtGui import QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.board import card_name
from notes_helper.core.flashcards import (
    CardRow,
    Grade,
    Session,
    count_due,
    day_text,
    local_day,
    wait_text,
)
from notes_helper.core.hoist import find, path_to
from notes_helper.core.model import NodeType, Style, TreeNode
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.importer.pipeline import library_path
from notes_helper.ui import shortcuts
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.library.notebook_card import ElidedLabel
from notes_helper.ui.reader.breadcrumb import SEPARATOR
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.themed import set_icon
from notes_helper.ui.workshop.cards_page import cards_text, on_day
from notes_helper.ui.workshop.picture import PictureLabel

GRADES: Final = (
    (Grade.MISSED, "Missed"),
    (Grade.HARD, "Hard"),
    (Grade.GOOD, "Good"),
    (Grade.EASY, "Easy"),
)
END_TEXT: Final = "End review"
UNDO_TEXT: Final = "Undo grade"
SHOW_TEXT: Final = "Show answer"
OPEN_TEXT: Final = "Open in note"
PRACTICE_TEXT: Final = "Practice"
NO_DATES_TEXT: Final = "This answer moves no dates."
NOT_SAVED_TEXT: Final = "This grade could not be saved ({error}). Try again."
CARD_WIDTH: Final = 860  # at most
QUESTION_SIZE: Final = 20  # the note's text size a question is drawn at, as a heading
QUESTION_SHARE: Final = 0.45  # of the card: a longer question scrolls
TEXT_TYPES: Final = frozenset({NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK, NodeType.LINE})
_GRADE_KEYS: Final = {Qt.Key(Qt.Key.Key_0 + grade): grade for grade, _ in GRADES}


@dataclass(frozen=True)
class Scope:
    """What is being gone through: ``notebook_id`` None is every notebook. ``title`` is the
    notebook's name for the header. ``guide``: the Getting started notebook, which the
    Workshop does not list."""

    notebook_id: int | None
    title: str
    guide: bool = False


def left_text(left: int, to_repeat: int) -> str:
    """The cards left, and apart from them those answered that come back: with one number, a
    student who answered six new cards still read "6 cards left" (task 9.17)."""
    first = left - to_repeat
    parts = [f"{cards_text(first)} left"] if first or not to_repeat else []
    parts += [f"{to_repeat} to repeat"] if to_repeat else []
    return "  ·  ".join(parts)


class _Rows(NoteView):
    """Rows of a note, only to read: the keyboard and the clicks stay the review's."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("reviewRows")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def show_rows(
        self, forest: list[TreeNode], text_size: int, image_path: Callable[[str], Path]
    ) -> None:
        self.set_note(forest, set(), text_size=text_size, show_pages=False, image_path=image_path)
        self.rows()  # all of them made: ``page_height`` must be right
        content = self.widget()
        if content is not None:  # a click goes to the view, which leaves the focus alone
            content.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.scroll_to_top()

    def page_height(self) -> int:
        content = self.widget()
        return content.heightForWidth(self.viewport().width()) if content is not None else 0

    def scroll_pages(self, pages: float) -> None:
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + round(self.viewport().height() * pages))


class GradeButton(NavButton):
    """A grade: its key, its name in its colour, and when the card would come back."""

    def __init__(self, grade: Grade, name: str) -> None:
        super().__init__()
        self.grade, self._name = grade, name
        self.setObjectName("gradeButton")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(68)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        key = QLabel(str(int(grade)))
        key.setObjectName("keyCap")
        key.setAlignment(Qt.AlignmentFlag.AlignCenter)
        key.setFixedSize(28, 28)
        self.name_label = QLabel(name)
        self.name_label.setObjectName("gradeName")
        self.name_label.setProperty("grade", name.lower())
        self.when_label = QLabel()
        self.when_label.setProperty("role", "muted")
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addStretch(1)
        words.addWidget(self.name_label)
        words.addWidget(self.when_label)
        words.addStretch(1)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 0, 8, 0)
        row.setSpacing(12)
        row.addWidget(key)
        row.addLayout(words, 1)
        for label in self.findChildren(QLabel):  # the click is the button's
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def show_when(self, text: str) -> None:
        self.when_label.setText(text)
        self.when_label.setVisible(bool(text))
        self.setAccessibleName(f"{self._name}, comes back in {text}" if text else self._name)


class _MissedRow(QFrame):
    def __init__(self, text: str, note: str) -> None:
        super().__init__()
        self.setObjectName("missedRow")
        self.setFixedHeight(60)
        name = ElidedLabel(text)
        name.setObjectName("missedText")
        where = ElidedLabel(note)
        where.setProperty("role", "muted")
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(name)
        words.addWidget(where)
        self.open_button = _open_button()
        self.open_button.setAccessibleName(f"{OPEN_TEXT}: {text}")
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 8, 12, 8)
        row.addLayout(words, 1)
        row.addWidget(self.open_button)


def _open_button() -> NavButton:
    button = NavButton(f" {OPEN_TEXT}")
    button.setObjectName("openInNote")
    button.setAccessibleName(OPEN_TEXT)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setIconSize(QSize(18, 18))
    set_icon(button, "open_external", "text", 18)
    button.setToolTip("Show this row in its note, in focus mode (O)")
    return button


class ReviewPage(QStackedWidget):
    """``finished``: End, Esc or Done, with nothing more to show. ``open_requested(note_id,
    node_id)``: a card's row, in its note."""

    finished = Signal()
    ended = Signal()  # no card is left, or End: it shows what came of it
    open_requested = Signal(int, int)

    def __init__(
        self,
        repo: Repository,
        library_dir: Path,
        prefs: AppSettings,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("reviewPage")
        self._repo, self._library_dir, self._prefs = repo, library_dir, prefs
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)
        self.session: Session | None = None
        self.scope = Scope(None, "")
        self._answer_shown = False
        self._ended = False
        self._branch: TreeNode | None = None
        self.bar = self._build_bar()
        self.undo_button = NavButton(f" {UNDO_TEXT}")
        self.undo_button.setAccessibleName(UNDO_TEXT)
        self.undo_button.setProperty("role", "plainLarge")
        self.undo_button.setIconSize(QSize(20, 20))
        set_icon(self.undo_button, "undo", "text", 20)
        shortcuts.set_tip(self.undo_button, "undo", "Take the last grade back ({keys})")
        self.undo_button.clicked.connect(self.undo)
        self.end_button = NavButton(END_TEXT)
        self.end_button.setProperty("role", "plainLarge")
        self.end_button.setToolTip("End the review (Esc). Every grade given is saved.")
        self.end_button.clicked.connect(self.end)
        self._card_page = self._build_card_page()
        self.end_page = self._build_end_page()
        self.addWidget(self._card_page)
        self.addWidget(self.end_page)

    # Building

    def _build_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("reviewBar")
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.left_label = QLabel()
        self.left_label.setProperty("role", "muted")
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        row.addWidget(self.progress, 1)
        row.addWidget(self.left_label)
        return bar

    def _build_card_page(self) -> QWidget:
        self.card = QFrame()
        self.card.setObjectName("reviewCard")
        self.card.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.path_label = ElidedLabel()
        self.path_label.setProperty("role", "muted")
        self.practice_label = QLabel(PRACTICE_TEXT)
        self.practice_label.setObjectName("practiceChip")
        self.open_button = _open_button()
        policy = self.open_button.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # nothing moves when the answer shows
        self.open_button.setSizePolicy(policy)
        self.open_button.clicked.connect(self.open_in_note)
        top = QHBoxLayout()
        top.setContentsMargins(32, 0, 18, 0)
        top.setSpacing(10)
        top.addWidget(PictureLabel("view_notes", 18))
        top.addWidget(self.path_label, 100)
        top.addWidget(self.practice_label, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        top.addWidget(self.open_button)
        self.question_view, self.answer_view = _Rows(), _Rows()
        self.divider = QFrame()
        self.divider.setObjectName("reviewDivider")
        self.divider.setFixedHeight(1)
        line = QHBoxLayout()
        line.setContentsMargins(32, 0, 32, 0)
        line.addWidget(self.divider)
        self._filler = QWidget()
        self._filler.setObjectName("reviewFiller")
        inside = QVBoxLayout(self.card)
        inside.setContentsMargins(2, 14, 2, 14)
        inside.setSpacing(0)
        inside.addLayout(top)
        inside.addWidget(self.question_view)
        inside.addLayout(line)
        inside.addWidget(self.answer_view, 1)
        inside.addWidget(self._filler, 1)

        self.show_button = NavButton(f"{SHOW_TEXT}    Space")
        self.show_button.setAccessibleName(SHOW_TEXT)
        self.show_button.setProperty("role", "primaryLarge")
        self.show_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_button.clicked.connect(self.show_answer)
        asking = QWidget()
        asked = QHBoxLayout(asking)
        asked.setContentsMargins(0, 0, 0, 0)
        asked.addWidget(self.show_button, 0, Qt.AlignmentFlag.AlignCenter)
        self.grade_buttons: dict[Grade, GradeButton] = {}
        grading = QWidget()
        self._grades = QGridLayout(grading)
        self._grades.setContentsMargins(0, 0, 0, 0)
        self._grades.setSpacing(12)
        for column, (grade, name) in enumerate(GRADES):
            button = GradeButton(grade, name)
            button.clicked.connect(lambda _checked=False, g=grade: self.grade(g))
            self.grade_buttons[grade] = button
            self._grades.addWidget(button, 0, column)
            self._grades.setColumnStretch(column, 1)
        self.foot = QStackedWidget()
        self.foot.setFixedHeight(68)
        self.foot.addWidget(asking)
        self.foot.addWidget(grading)
        self.note_label = QLabel()
        self.note_label.setProperty("role", "muted")
        self.note_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.note_label.setFixedHeight(20)

        middle = QWidget()
        middle.setMaximumWidth(CARD_WIDTH)
        column_ = QVBoxLayout(middle)
        column_.setContentsMargins(0, 0, 0, 12)
        column_.setSpacing(16)
        column_.addWidget(self.card, 1)
        column_.addWidget(self.foot)
        column_.addWidget(self.note_label)
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(middle, 1000)
        row.addStretch(1)
        return page

    def _build_end_page(self) -> QWidget:
        box = QFrame()
        box.setObjectName("reviewEnd")
        box.setProperty("role", "card")
        box.setMaximumWidth(800)
        picture = PictureLabel("check", 32, "accent")
        picture.setObjectName("workshopEmptyIcon")
        picture.setFixedSize(64, 64)
        self.end_title = QLabel()
        self.end_title.setObjectName("reviewEndTitle")
        self.end_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.end_text = QLabel()
        self.end_text.setProperty("role", "muted")
        self.end_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        counts = QHBoxLayout()
        counts.setSpacing(12)
        self.count_labels: dict[Grade, QLabel] = {}
        for grade, name in GRADES:
            tile = QFrame()
            tile.setObjectName("gradeCount")
            number = QLabel()
            number.setObjectName("gradeNumber")
            label = QLabel(name)
            label.setObjectName("gradeName")
            label.setProperty("grade", name.lower())
            inside = QVBoxLayout(tile)
            inside.setContentsMargins(8, 10, 8, 10)
            inside.setSpacing(0)
            for text in (number, label):
                text.setAlignment(Qt.AlignmentFlag.AlignCenter)
                inside.addWidget(text)
            self.count_labels[grade] = number
            counts.addWidget(tile, 1)
        self.missed_label = QLabel("Missed")
        self.missed_label.setObjectName("missedTitle")
        host = QWidget()
        host.setObjectName("missedRows")
        self._missed_layout = QVBoxLayout(host)
        self._missed_layout.setContentsMargins(0, 0, 0, 0)
        self._missed_layout.setSpacing(8)
        self._missed_layout.addStretch(1)
        self.missed_area = QScrollArea()
        self.missed_area.setObjectName("missedArea")
        self.missed_area.setWidgetResizable(True)
        self.missed_area.setFrameShape(QFrame.Shape.NoFrame)
        self.missed_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.missed_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.missed_area.setWidget(host)
        self.missed_rows: list[_MissedRow] = []
        self.done_button = NavButton("Done")
        self.done_button.setProperty("role", "primaryLarge")
        self.done_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.done_button.clicked.connect(self.finished)
        column = QVBoxLayout(box)
        column.setContentsMargins(32, 28, 32, 24)
        column.setSpacing(8)
        column.addWidget(picture, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addSpacing(6)
        column.addWidget(self.end_title)
        column.addWidget(self.end_text)
        column.addSpacing(12)
        column.addLayout(counts)
        column.addSpacing(8)
        column.addWidget(self.missed_label)
        column.addWidget(self.missed_area, 1)
        column.addStretch(0)
        column.addWidget(self.done_button, 0, Qt.AlignmentFlag.AlignHCenter)
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 24)
        row.addStretch(1)
        row.addWidget(box, 1000, Qt.AlignmentFlag.AlignTop)
        row.addStretch(1)
        self._end_box = box
        return page

    # The review

    @property
    def active(self) -> bool:
        """A review is on, waiting, or showing what came of it."""
        return self.session is not None

    @property
    def left(self) -> int | None:
        """The cards still to do; 0 at the end, None with no review."""
        return None if self.session is None else (0 if self._ended else self.session.left)

    @property
    def answer_shown(self) -> bool:
        return self._answer_shown

    def start(self, session: Session, scope: Scope) -> None:
        self.session, self.scope, self._ended = session, scope, False
        self._show_card()

    def stop(self) -> None:
        """Forget the review. Every grade given is stored already."""
        self.session, self._branch, self._ended = None, None, False

    def resume(self) -> None:
        """The page shows again: go on with the same card, as its note has it now, without
        the cards that are gone."""
        session = self.session
        if session is None:
            return
        there = {c.node_id for c in self._repo.list_cards(self.scope.notebook_id)}
        for node_id in session.node_ids:
            if node_id not in there:
                session.drop(node_id)
        if self._ended:
            self._show_end()
        else:
            before = self._branch.node.id if self._branch is not None else None
            now = session.current
            same = now is not None and now.node_id == before
            self._show_card(answer=self._answer_shown and same)

    def _show_card(self, *, answer: bool = False) -> None:
        session = self.session
        assert session is not None
        card = session.current
        if card is None:
            self._show_end()
            return
        forest = self._repo.load_tree(card.note_id)
        branch = find(forest, card.node_id)
        if branch is None:  # its row went this very moment
            session.drop(card.node_id)
            self._show_card()
            return
        self._branch = branch
        self._answer_shown = answer
        session.rules = store.flashcard_rules(self._prefs)
        self._show_bar()
        self.path_label.set_full_text(self._path(card, forest))
        width = self.path_label.fontMetrics().horizontalAdvance(self.path_label.full_text())
        self.path_label.setMaximumWidth(width + 4)
        counts = session.counts()
        self.practice_label.setVisible(not counts)
        node = branch.node
        if node.type in TEXT_TYPES:  # whatever it is in the note, drawn as a big title
            node = replace(node, type=NodeType.HEADING, style=Style())
        self.question_view.show_rows([TreeNode(node, [])], QUESTION_SIZE, self._image)
        self.answer_view.show_rows(branch.children, self._prefs.get(store.TEXT_SIZE), self._image)
        self.note_label.setText("")
        if counts and self._prefs.get(store.GRADE_DATES):
            now = self.clock()
            times = {g: wait_text(m.due, now) for g, m in session.outcomes(now).items()}
        else:
            times = {}
        for grade, button in self.grade_buttons.items():
            button.show_when(times.get(grade, ""))
        self.setCurrentWidget(self._card_page)
        self._show_side()

    def _show_side(self) -> None:
        """The question alone, or with its answer and the grades."""
        shown = self._answer_shown
        self.divider.setVisible(shown)
        self.answer_view.setVisible(shown)
        self._filler.setVisible(not shown)
        self.open_button.setVisible(shown)
        self.foot.setCurrentIndex(int(shown))
        if self.session is not None and not self.session.counts():
            self.note_label.setText(self._practice_text() if shown else "")
        self._fit_question()

    def _practice_text(self) -> str:
        memory = self.session.memory() if self.session is not None else None
        today = local_day(self.clock())
        if memory is None or local_day(memory.due) <= today:
            return NO_DATES_TEXT
        return f"Not due until {day_text(local_day(memory.due), today)}. {NO_DATES_TEXT}"

    def _fit_question(self) -> None:
        room = max(round(self.card.height() * QUESTION_SHARE), 90)
        self.question_view.setFixedHeight(min(max(self.question_view.page_height(), 60), room))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._branch is not None:
            self._fit_question()

    def _image(self, stored: str) -> Path:
        return library_path(self._library_dir, stored)

    def _path(self, card: CardRow, forest: list[TreeNode]) -> str:
        """Where the card is: its notebook if there are several, its note, the rows above."""
        note = self._repo.get_note(card.note_id)
        names = [note.title] if note is not None else []
        if self.scope.notebook_id is None:
            book = self._repo.get_notebook(card.notebook_id)
            names[:0] = [book.name] if book is not None else []
        for node in path_to(forest, card.node_id)[:-1]:
            name = card_name(node.type, node.content)
            if not names or name != names[-1]:  # often the note's title again
                names.append(name)
        return f"  {SEPARATOR}  ".join(names)

    def _show_bar(self) -> None:
        session = self.session
        if session is None:
            return
        self.progress.setRange(0, 100)
        self.progress.setValue(round(session.progress * 100))
        self.left_label.setText(left_text(session.left, session.to_repeat))
        self.undo_button.setEnabled(session.can_undo and not self._ended)

    @Slot()
    def show_answer(self) -> None:
        if self.session is None or self._ended or self._answer_shown:
            return
        self._answer_shown = True
        self.card.setFocus(Qt.FocusReason.OtherFocusReason)  # before its button hides
        self._show_side()

    def grade(self, grade: Grade) -> bool:
        """Grade the card once its answer shows, store it, and go on to the next."""
        session = self.session
        if session is None or self._ended or not self._answer_shown:
            return False
        graded = session.grade(grade, self.clock())
        memory = graded.memory
        if memory is not None and not self._stored(
            lambda: self._repo.record_review(graded.node_id, grade, memory)
        ):
            session.undo()
            return False
        self._go_on()
        return True

    @Slot()
    def undo(self) -> bool:
        """Take the last grade back: its card shows again with its answer, to grade. If that
        cannot be stored, the review stays on the card on screen (task 9.1)."""
        session = self.session
        if session is None or self._ended or not session.can_undo:
            return False
        last = session.last
        assert last is not None
        if last.stored and not self._stored(
            lambda: self._repo.undo_review(last.node_id, last.before)
        ):
            self.focus_start()  # not on Undo: Space is for this card's answer
            return False
        session.undo()
        self._go_on(answer=True)
        return True

    def _stored(self, write: Callable[[], None]) -> bool:
        try:
            write()
        except SAVE_ERRORS as error:
            self.note_label.setText(NOT_SAVED_TEXT.format(error=error))
            return False
        return True

    def _go_on(self, *, answer: bool = False) -> None:
        """The next card. The focus waits on the card meanwhile: the button that had it may
        go, and would hand it to whatever is next to it."""
        self.card.setFocus(Qt.FocusReason.OtherFocusReason)
        self._show_card(answer=answer)
        self.focus_start()

    @Slot()
    def end(self) -> None:
        """End, or Esc: what came of the cards graded; with none, straight back."""
        session = self.session
        if session is None:
            return
        if self._ended or not session.first_grades:
            self.finished.emit()
            return
        self._show_end()
        self.focus_start()

    def _show_end(self) -> None:
        session = self.session
        assert session is not None
        grades = session.first_grades
        if not grades and not session.total:  # every card is gone
            self.finished.emit()
            return
        self._ended, self._branch = True, None
        self.end_title.setText(f"{cards_text(len(grades))} reviewed")
        self.end_text.setText(self._what_next())
        for grade, label in self.count_labels.items():
            label.setText(str(sum(g is grade for g in grades.values())))
        for old in self.missed_rows:
            self._missed_layout.removeWidget(old)
            old.hide()
            old.deleteLater()
        self.missed_rows = []
        for node_id in (i for i, g in grades.items() if g is Grade.MISSED):
            node = self._repo.get_node(node_id)
            note = self._repo.get_note(node.note_id) if node is not None else None
            if node is None or note is None:
                continue
            row = _MissedRow(card_name(node.type, node.content), note.title)
            row.open_button.clicked.connect(
                lambda _checked=False, a=note.id, b=node_id: self.open_requested.emit(a, b)
            )
            self._missed_layout.insertWidget(len(self.missed_rows), row)
            self.missed_rows.append(row)
        shown = min(len(self.missed_rows), 4)
        self.missed_label.setVisible(bool(shown))
        self.missed_area.setVisible(bool(shown))
        self.missed_area.setMinimumHeight(max(shown * 68 - 8, 0))
        self._show_bar()
        self.setCurrentWidget(self.end_page)
        self.ended.emit()

    def _what_next(self) -> str:
        if self.scope.guide:
            return "Only practice: cards of Getting started are never due."
        now = self.clock()
        guide = guide_id(self._repo, self._prefs)
        cards = self._repo.list_cards(
            self.scope.notebook_id, without=() if guide is None else (guide,)
        )
        count = count_due(cards, now, store.flashcard_rules(self._prefs))
        if count.due:
            return f"{count.due} still due today"
        if count.next_day is None:
            return "Nothing more is due."
        return f"Next: {cards_text(count.next_count)} {on_day(count.next_day, local_day(now))}"

    @Slot()
    def open_in_note(self) -> None:
        card = self.session.current if self.session is not None else None
        if card is not None and self._answer_shown and not self._ended:
            self.open_requested.emit(card.note_id, card.node_id)

    # Keys

    def focus_start(self) -> None:
        """The focus: Show answer, then the card with its answer, and Done at the end."""
        if self.session is None:
            return
        target: QWidget = self.card if self._answer_shown else self.show_button
        if self._ended:
            target = self.done_button
        target.setFocus(Qt.FocusReason.OtherFocusReason)

    def handle_key(self, event: QKeyEvent) -> bool:
        """A key pressed anywhere on the Workshop during a review, that the widget with the
        focus had no use for. True if the review used it."""
        session = self.session
        if session is None:
            return False
        if shortcuts.matches("undo", event):
            self.undo()
            return True
        key = Qt.Key(event.key())
        if event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            return False
        if key == Qt.Key.Key_Escape:
            self.end()
            return True
        if self._ended:
            return False
        if key in _GRADE_KEYS:
            if not event.isAutoRepeat():
                self.grade(_GRADE_KEYS[key])
            return True
        if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.show_answer()
            return True
        if key == Qt.Key.Key_O:
            self.open_in_note()
            return True
        steps = {
            Qt.Key.Key_Up: -0.15,
            Qt.Key.Key_Down: 0.15,
            Qt.Key.Key_PageUp: -0.9,
            Qt.Key.Key_PageDown: 0.9,
        }
        if key in steps:
            (self.answer_view if self._answer_shown else self.question_view).scroll_pages(
                steps[key]
            )
            return True
        return False
