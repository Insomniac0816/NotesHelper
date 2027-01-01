"""Settings > Shortcuts."""

from __future__ import annotations

from functools import partial
from typing import Final

from PySide6.QtCore import Slot
from PySide6.QtGui import (
    QKeySequence,
)
from PySide6.QtWidgets import (
    QLabel,
    QVBoxLayout,
    QWidget,
)

from notes_helper.ui import shortcuts
from notes_helper.ui.settings.controls import (
    KeyCaps,
    SettingRow,
    ShortcutRecorder,
)
from notes_helper.ui.settings.page_kit import Page, PageKit, Steps
from notes_helper.ui.shortcuts import SHORTCUTS, Group, shown_forms

SHORTCUTS_INTRO: Final = (
    "Click Change, then press the keys you want; Esc cancels. Keys for moving between "
    "rows, searching and typing are fixed."
)
# The shortcuts whose name does not say when or where they work (task 9.30).
SHORTCUTS_EXPLAINED: Final = frozenset(
    (
        "full_screen",
        "scroll_table",
        "find",
        "pdf_focus",
        "pdf_page_previous",
        "pdf_page_next",
        "pdf_first_page",
        "pdf_last_page",
        "pdf_zoom_in",
        "pdf_zoom_out",
        "pdf_fit_width",
        "pdf_crop",
        "pdf_link",
        "hoist",
        "outline",
        "subscript",
        "superscript",
        "symbol",
        "link",
        "follow_link",
        "paste_rows",
        "row_menu",
        "more_tools",
        "split_row",
        "line_break",
        "join_rows",
        "stop_typing",
        "equation",
        "highlight",
        "flashcard",
        "review_show",
        "review_grade",
        "review_open",
        "board_new",
        "board_connect",
        "board_line",
        "view_zoom",
        "view_reset",
    )
)
FIXED_KEYS_TIP: Final = "Fixed: these keys can't be changed"


class ShortcutsPage(Page):
    """Every shortcut with its keys; most can be recorded again."""

    def __init__(self, kit: PageKit) -> None:
        super().__init__(kit)
        self.recorders: dict[str, ShortcutRecorder] = {}
        self._fixed_caps: dict[str, KeyCaps] = {}
        self._shortcut_rows: dict[str, SettingRow] = {}

    def build(self, layout: QVBoxLayout) -> Steps:
        intro = QLabel(SHORTCUTS_INTRO)
        intro.setObjectName("pageIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        for group in Group:
            section = self.kit.section(layout, group.value)
            for item in SHORTCUTS:
                if item.group is not group:
                    continue
                control: QWidget
                if shortcuts.can_record(item.name):
                    recorder = ShortcutRecorder(shown_forms(item))
                    recorder.setAccessibleName(f"{item.label} keys")
                    recorder.started.connect(partial(self._stop_others, item.name))
                    recorder.recorded.connect(partial(self._on_recorded, item.name))
                    recorder.reset_clicked.connect(partial(self.reset_shortcut, item.name))
                    recorder.stopped.connect(partial(self._show_description, item.name))
                    self.recorders[item.name] = recorder
                    control = recorder
                else:
                    control = self._fixed_caps.setdefault(item.name, KeyCaps(shown_forms(item)))
                    control.setToolTip(FIXED_KEYS_TIP)
                clear = item.name not in SHORTCUTS_EXPLAINED
                row = self.kit.row(
                    section,
                    item.label,
                    "" if clear else item.description,
                    control,
                    found_by=item.description if clear else "",
                )
                self._shortcut_rows[item.name] = row
                # Found by its keys too: "ctrl+shift+o", "alt+right".
                self.kit.extra_search[row] = " ".join(shortcuts.keys(item.name))
                yield
        self.kit.refreshers.append(self._show_shortcuts)

    @property
    def key_caps(self) -> dict[str, KeyCaps]:
        """The caps shown for each shortcut, by name (for tests)."""
        shown = {name: recorder.caps for name, recorder in self.recorders.items()}
        return {**self._fixed_caps, **shown}

    def record_shortcut(self, name: str) -> ShortcutRecorder:
        """Start recording keys for shortcut ``name`` (what Change does)."""
        recorder = self.recorders[name]
        recorder.start()
        return recorder

    def _stop_others(self, name: str) -> None:
        for other, recorder in self.recorders.items():
            if other != name:
                recorder.stop()

    def _on_recorded(self, name: str, keys: str) -> None:
        problem = shortcuts.check_keys(name, keys)
        if problem is not None:
            self._show_description(name, problem)  # keep recording: try other keys
            return
        own = shortcuts.shortcut(name)
        is_own = QKeySequence(keys) in [QKeySequence(k) for k in own.keys]
        self.prefs.set_custom_shortcut(name, None if is_own else keys)
        self.recorders[name].stop()

    @Slot()
    def reset_shortcut(self, name: str) -> None:
        """Back to the shortcut's own keys."""
        self.prefs.set_custom_shortcut(name, None)

    def _show_description(self, name: str, problem: str = "") -> None:
        text = shortcuts.shortcut(name).description if name in SHORTCUTS_EXPLAINED else ""
        self.kit.set_description(self._shortcut_rows[name], problem or text, warning=bool(problem))

    def _show_shortcuts(self) -> None:
        shortcuts.set_custom(self.prefs.custom_shortcuts())  # before the keys are shown
        for name, recorder in self.recorders.items():
            item = shortcuts.shortcut(name)
            recorder.show_keys(shown_forms(item), custom=shortcuts.is_custom(name))
