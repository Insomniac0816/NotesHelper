"""The search in Settings (task 6.15)."""

from __future__ import annotations

import html
import re
from typing import Final

from PySide6.QtCore import QObject, Qt, Slot
from PySide6.QtGui import (
    QTextDocumentFragment,
)
from PySide6.QtWidgets import (
    QLabel,
    QWidget,
)

from notes_helper.core.search import count_text, short_count_text
from notes_helper.ui.overlay import (
    popup_open,
)
from notes_helper.ui.search_field import SearchBar
from notes_helper.ui.settings.controls import (
    SettingRow,
)
from notes_helper.ui.settings.page_about import AboutPage
from notes_helper.ui.settings.page_kit import CATEGORIES, PageKit
from notes_helper.ui.theme import current_tokens

# Everyday words a setting is found by, though the page does not say them (task 9.17).
CATEGORY_WORDS: Final = {
    "flashcards": "quiz exam test spaced repetition",
    "notemate": "pet mascot companion",
    "shortcuts": "hotkeys hot keys key bindings",
    "wallpaper": "background image",
}


class Finder(QObject):
    """Finds settings by the words in the search bar, and marks them on the page."""

    def __init__(self, kit: PageKit, bar: SearchBar, about: AboutPage) -> None:
        super().__init__(kit.screen)
        self.kit = kit
        self.screen = kit.screen
        self.bar = bar
        self._about = about  # its changelog is found too, and opens
        self.matches: list[SettingRow] = []
        self.current_match: int | None = None
        self._marked: dict[QLabel, tuple[str, str]] = {}  # label -> (plain, marked) text
        bar.textChanged.connect(self._on_search_changed)
        bar.next_requested.connect(self.next_match)
        bar.previous_requested.connect(self.previous_match)
        bar.previous_button.clicked.connect(self.previous_match)
        bar.next_button.clicked.connect(self.next_match)

    @property
    def query(self) -> str:
        return " ".join(self.bar.text().split())

    def search_text(self, row: SettingRow) -> str:
        """What ``row`` is found by anywhere in it: its title, its description (shown or
        not) and a shortcut's keys."""
        words = (
            row.title,
            row.description_label.text(),
            row.found_by,
            self.kit.extra_search.get(row, ""),
        )
        return " ".join(plain_text(w) for w in words)

    def heading_text(self, row: SettingRow) -> str:
        """What ``row`` is found by at the start of a word: its section and category
        ("study" finds all of Study mode; "page" does not find all of Homepage), and other
        words a student may have for them or for it (task 9.17)."""
        key, index = self.kit.place[row]
        section = self.kit.sections[key][index].title_label.text()
        name = next(n for k, _g, _i, n in CATEGORIES if k == key)
        also = f"{CATEGORY_WORDS.get(key, '')} {self.kit.other_words.get(row, '')}"
        return f"{section} {name} {also}"

    def is_match(self, row: SettingRow, query: str) -> bool:
        needle = _needle(query)
        if needle.search(self.search_text(row).casefold()):
            return True
        return any(needle.match(w) for w in _word_starts(self.heading_text(row)))

    @Slot(str)
    def _on_search_changed(self, _text: str) -> None:
        self._find()
        if self.matches:
            self._show_match()

    def _find(self) -> None:
        """Find the query again: the rows it matches, in page order. The first is the
        current match."""
        query = self.query.casefold()
        self._unmark()
        rows = [r for r in self.kit.rows if not r.isHidden()]  # not a row that does not count
        self.matches = [r for r in rows if self.is_match(r, query)] if query else []
        self.current_match = 0 if self.matches else None
        self._mark()
        self._show_count()

    @Slot()
    def next_match(self) -> None:
        self._step(1)

    @Slot()
    def previous_match(self) -> None:
        self._step(-1)

    def _step(self, step: int) -> None:
        if not self.matches or popup_open(self.screen):
            return
        current = self.current_match if self.current_match is not None else -step
        self.current_match = (current + step) % len(self.matches)
        self._mark()
        self._show_count()
        self._show_match()

    def _show_match(self) -> None:
        """Open the current match's category in the list and scroll its card into view."""
        if self.current_match is None:
            return
        row = self.matches[self.current_match]
        key, _ = self.kit.place[row]
        self.screen.nav.set_open(key, True)
        if row is self._about.version_row and self._match_in_changelog():
            self._about.set_changelog_open(True)
            row_layout = row.layout()
            if row_layout is not None:
                row_layout.activate()  # its new height counts for the scroll below
        self.screen.show_row(row)

    def _match_in_changelog(self) -> bool:
        query = self.query
        row = self._about.version_row
        shown = f"{row.title} {plain_text(row.description_label.text())}".casefold()
        return bool(query) and not _needle(query).search(shown)

    def _show_count(self) -> None:
        searching = bool(self.query)
        count, current = len(self.matches), self.current_match
        full = count_text(count, current) if searching else ""
        short = short_count_text(count, current) if searching else ""
        self.bar.set_searching(searching, full, short)
        self.bar.match_count.setToolTip(full)
        for button in (self.bar.previous_button, self.bar.next_button):
            button.setEnabled(count > 0)
        counts: dict[str, int] = {}
        per_section: dict[tuple[str, int], int] = {}
        for row in self.matches:
            key, index = self.kit.place[row]
            counts[key] = counts.get(key, 0) + 1
            per_section[(key, index)] = per_section.get((key, index), 0) + 1
        self.screen.nav.set_counts(counts, per_section)

    def _mark(self) -> None:
        """Highlight the query in the matching cards, and tint the current one."""
        query = self.query
        tokens = current_tokens()
        for number, row in enumerate(self.matches):
            current = number == self.current_match
            _set_property(row, "match", "current" if current else "yes")
            background = tokens.match_current_bg if current else tokens.match_bg
            colour = tokens.on_match_current if current else tokens.text
            for label in (row.title_label, row.description_label):
                if label.shortened:
                    continue  # the row's tint says it matches
                plain = self._marked.get(label, (label.text(), ""))[0]
                marked = marked_html(plain, query, background, colour)
                if marked is None:
                    continue
                label.setTextFormat(Qt.TextFormat.RichText)
                label.setText(marked)
                self._marked[label] = (plain, marked)

    def _unmark(self) -> None:
        """Every card back to plain text. A label whose text changed since (a backup
        finished, say) keeps its new text."""
        for row in self.matches:
            _set_property(row, "match", "")
        for label, (plain, marked) in self._marked.items():
            if label.text() == marked:
                label.setText(plain)
            label.setTextFormat(Qt.TextFormat.AutoText)
        self._marked.clear()

    def restyle(self) -> None:
        if self.matches:  # the highlight colours are the theme's
            self._unmark()
            self._mark()


def plain_text(text: str) -> str:
    """A label's text without the search's own markup."""
    return QTextDocumentFragment.fromHtml(text).toPlainText() if "<span" in text else text


def _word_starts(text: str) -> list[str]:
    """``text`` from the start of each of its words, in lower case: "Study mode" gives
    "study mode" and "mode"."""
    lower = text.casefold()
    return [
        lower[i:]
        for i, c in enumerate(lower)
        if c.isalnum() and (i == 0 or not lower[i - 1].isalnum())
    ]


def _needle(query: str) -> re.Pattern[str]:
    """What finds ``query`` in lower-case text. "color" and "colour" find each other (task
    8.28): the app writes "colour", and many students type "color"."""
    return re.compile(re.sub("colou?r", "colou?r", re.escape(query.casefold())))


def marked_html(text: str, query: str, background: str, colour: str) -> str | None:
    """``text`` as rich text with each match of ``query`` (any case) highlighted, or None
    when it holds no match."""
    if not query or not text:
        return None
    lower, needle = text.casefold(), _needle(query)
    if len(lower) != len(text) or not needle.search(lower):
        return None  # casefold changed the length: no safe places to mark
    parts: list[str] = []
    at = 0
    for match in needle.finditer(lower):
        found, end = match.span()
        parts.append(html.escape(text[at:found]))
        parts.append(
            f'<span style="background-color:{background}; color:{colour};">'
            f"{html.escape(text[found:end])}</span>"
        )
        at = end
    parts.append(html.escape(text[at:]))
    return "".join(parts).replace("\n", "<br>")


def _set_property(widget: QWidget, name: str, value: str) -> None:
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
