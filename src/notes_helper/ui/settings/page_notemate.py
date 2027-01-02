"""Settings > Notemate.

Notemate (task 8.20, ``docs/design/Settings — Notemate.svg``): the picture over the
notebook screen. Task 8.21: Idle pictures is a set, the main picture first, then its
variants. Add… copies a picture into the library (``NotemateFiles``); Remove and "Use as
main" act on the one picked in the strip, and a copy no set uses is deleted. A file that
cannot be one gets its reason under its row, in the danger colour. Task 8.22: Reactions,
a switch and a set like Idle's for each of Typing, Happy and Sleeping (greyed out while
the switch is off); Add… on any row also takes a notemate pack (.zip,
``core.notemate_pack``), which asks before replacing or adding to a set with pictures and
then names every picture it skipped.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from notes_helper.core import notemate
from notes_helper.core.notemate_idle import (
    MAX_IDLE_PICTURES,
    MAX_PICTURES,
    MAX_REACTION_PICTURES,
    Liveliness,
    State,
    add_limit,
    max_pictures,
)
from notes_helper.core.notemate_pack import (
    OVER_CAP_REASON,
    STATE_NAMES,
    UNREADABLE_REASON,
    NotematePack,
    PackError,
    Skipped,
)
from notes_helper.core.notemate_react import REACTIONS, SLEEP_AFTER, TYPING_LINGER
from notes_helper.ui import shortcuts
from notes_helper.ui.notemate.controls import CornerPicker, NotemateSet, NotemateStrip
from notes_helper.ui.notemate.files import FILE_FILTER as NOTEMATE_FILTER
from notes_helper.ui.notemate.files import NotemateFileError, NotemateFiles, problem_text
from notes_helper.ui.notemate.view import BROKEN_TEXT as NOTEMATE_BROKEN_TEXT
from notes_helper.ui.overlay import (
    ConfirmPopup,
    MessagePopup,
    show_popup,
)
from notes_helper.ui.settings import store
from notes_helper.ui.settings.controls import (
    PercentField,
    SettingRow,
    SettingsSection,
)
from notes_helper.ui.settings.page_kit import Page, PageKit, Steps

# Notemate (task 8.20)
NOTEMATE_INTRO: Final = (
    "A small picture that keeps you company inside a notebook. Drag it to move it; drag "
    "its corner or scroll over it to resize."
)
NOTEMATE_PICTURE_TEXT: Final = (
    "The main picture plays most of the time; now and then a variant (a blink, a stretch) "
    "plays once. GIF, animated WebP, PNG or JPEG, or a notemate pack (.zip) that fills "
    "every state at once. Copies are kept in the library, so the originals can move."
)
# Task 8.22: the reactions.
NOTEMATE_REACTIONS_TEXT: Final = (
    "Switch to the pictures below as you type, save or rest. Off: the Idle pictures only."
)
NOTEMATE_STATE_NAMES: Final = STATE_NAMES
NOTEMATE_STATE_TITLES: Final = {
    State.IDLE: "Idle pictures",
    State.TYPING: "Typing",
    State.HAPPY: "Happy",
    State.SLEEPING: "Sleeping",
}
NOTEMATE_STATE_TEXTS: Final = {
    State.IDLE: NOTEMATE_PICTURE_TEXT,
    State.TYPING: (
        f"While you type in edit mode. Back to Idle {TYPING_LINGER:g} s after the last key, "
        "when its loop ends."
    ),
    State.HAPPY: "On Save and when a study round is finished. Plays one loop, then back to Idle.",
    State.SLEEPING: (
        f"After {SLEEP_AFTER / 60:g} minutes with no keyboard or mouse input in a notebook. "
        "Wakes on the next input."
    ),
}
NOTEMATE_NO_PICTURES_TEXT: Final = "No pictures: the notemate stays on Idle."
NOTEMATE_REACTION_BROKEN_TEXT: Final = "A picture here can't be read any more. Remove it."
PACK_ASK_TITLE: Final = 'Add the pack "{name}"?'
PACK_ASK_TEXT: Final = (
    "{states} already {verb} pictures. Replace them, or add the pack's after them?"
)
PACK_DONE_TITLE: Final = "Pack added"
NOTEMATE_HINT_TEXT: Final = (
    f"Up to {MAX_PICTURES} pictures, or {MAX_IDLE_PICTURES} from a pack.\n"
    "Arrow keys pick one; Delete removes it."
)
NOTEMATE_REACTION_HINT_TEXT: Final = (
    f"Up to {MAX_REACTION_PICTURES} pictures.\nArrow keys pick one; Delete removes it."
)
NOTEMATE_VARIANT_BROKEN_TEXT: Final = "A variant's picture can't be read any more. Remove it."
NOTEMATE_LIVELINESS_TITLE: Final = "Liveliness"  # task 9.14
NOTEMATE_LIVELINESS_TEXT: Final = (
    "How often a variant plays. Calm waits twice as long as Normal; Lively, half as long."
)
NOTEMATE_SHOW_TEXT: Final = "Inside a notebook only. {keys} shows or hides it there too."
NOTEMATE_SIZE_TEXT: Final = (
    f"Its longer side, from {notemate.MIN_SIZE} to {notemate.MAX_SIZE} px. Keeps the "
    "picture's shape."
)
NOTEMATE_OPACITY_TEXT: Final = "Lower lets the notes show through it."
NOTEMATE_CLICK_TEXT: Final = (
    "The notemate ignores the mouse, so clicks reach the notes under it. Move and size it "
    "here instead."
)
NOTEMATE_PLACEMENT_TEXT: Final = (
    "Start it in a corner of the notebook screen; drag it anywhere from there. Arrow keys "
    "pick a corner."
)
NOTEMATE_RESET_TEXT: Final = (
    f"Back to the bottom-right corner at {notemate.DEFAULT_SIZE} px, wherever it was dragged."
)
NOTEMATE_CHOOSE_TITLE: Final = "Choose a notemate picture"


@dataclass
class NotemateSetRow:
    """One state's row of the notemate (tasks 8.21, 8.22): its Add… button, its strip
    of pictures, and Use as main and Remove for the picked one."""

    state: State
    row: SettingRow
    add: QPushButton
    strip: NotemateStrip
    panel: NotemateSet
    use_main: QPushButton
    remove: QPushButton


class NotematePage(Page):
    """The notemate's pictures for each state, its look and its place."""

    def __init__(self, kit: PageKit, files: NotemateFiles) -> None:
        super().__init__(kit)
        self.notemate_files = files
        self._notemate_errors: dict[State, str] = {}  # why the last file chosen failed
        self.notemate_sets: dict[State, NotemateSetRow] = {}  # task 8.22: by state
        self.notemate_pack_popup: ConfirmPopup | None = None  # the last pack question
        self.notemate_pack_report: MessagePopup | None = None  # what the last pack added
        self._notemate_rows: list[SettingRow] = []  # greyed out with no notemate

    def build(self, layout: QVBoxLayout) -> Steps:
        intro = QLabel(NOTEMATE_INTRO)
        intro.setObjectName("pageIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        picture = self.kit.section(layout, "Picture")
        # Task 8.21: the Idle set, main first, then its variants.
        idle = self._notemate_set_row(picture, State.IDLE)
        self.notemate_add = idle.add
        self.notemate_strip = idle.strip
        self.notemate_use_main = idle.use_main
        self.notemate_remove = idle.remove
        self.notemate_picture_row = idle.row
        self.kit.extra_search[idle.row] = "gif webp animated mascot companion zip pack"
        self.notemate_liveliness_row = self.kit.row(
            picture,
            NOTEMATE_LIVELINESS_TITLE,
            NOTEMATE_LIVELINESS_TEXT,
            self.kit.segmented(
                store.NOTEMATE_LIVELINESS,
                [
                    (Liveliness.CALM, "Calm"),
                    (Liveliness.NORMAL, "Normal"),
                    (Liveliness.LIVELY, "Lively"),
                ],
                NOTEMATE_LIVELINESS_TITLE,
            ),
        )
        self.kit.extra_search[self.notemate_liveliness_row] = "variants often calm lively timing"
        self.notemate_show_row = self.kit.row(
            picture,
            "Show the notemate",
            NOTEMATE_SHOW_TEXT.format(keys=shortcuts.tip_keys("notemate")),
            self.kit.toggle(store.NOTEMATE_SHOWN, "Show the notemate"),
        )
        # Task 8.22: the reactions, each with a set like Idle's, and their switch.
        yield
        reactions = self.kit.section(layout, "Reactions")
        self.notemate_reactions_row = self.kit.row(
            reactions,
            "React to what you do",
            NOTEMATE_REACTIONS_TEXT,
            self.kit.toggle(store.NOTEMATE_REACTIONS, "React to what you do"),
        )
        self.kit.extra_search[self.notemate_reactions_row] = "typing happy sleeping reactions"
        for state in REACTIONS:
            self._notemate_set_row(reactions, state)
        yield
        look = self.kit.section(layout, "Size and look")
        size = PercentField(
            notemate.MAX_SIZE, "Notemate size", bottom=notemate.MIN_SIZE, suffix=" px"
        )
        size.changed.connect(lambda number: self.prefs.set(store.NOTEMATE_SIZE, number))
        self.kit.refreshers.append(lambda: size.set_value(self.prefs.get(store.NOTEMATE_SIZE)))
        self.kit.controls[store.NOTEMATE_SIZE.key] = size
        opacity = PercentField(100, "Notemate opacity", bottom=notemate.MIN_OPACITY)
        opacity.changed.connect(lambda number: self.prefs.set(store.NOTEMATE_OPACITY, number))
        self.kit.refreshers.append(
            lambda: opacity.set_value(self.prefs.get(store.NOTEMATE_OPACITY))
        )
        self.kit.controls[store.NOTEMATE_OPACITY.key] = opacity
        self._notemate_rows = [
            self.notemate_liveliness_row,
            self.notemate_show_row,
            self.notemate_reactions_row,
            self.kit.row(look, "Size", control=size, found_by=NOTEMATE_SIZE_TEXT),
            self.kit.row(look, "Opacity", control=opacity, found_by=NOTEMATE_OPACITY_TEXT),
            self.kit.row(
                look,
                "Click-through",
                NOTEMATE_CLICK_TEXT,
                self.kit.toggle(store.NOTEMATE_CLICK_THROUGH, "Click-through"),
            ),
        ]
        yield
        position = self.kit.section(layout, "Position")
        self.corner_picker = CornerPicker()
        self.corner_picker.picked.connect(
            lambda corner: self.prefs.set_notemate_place(notemate.CORNER_FRACTIONS[corner])
        )
        self.notemate_reset = QPushButton("Reset")
        self.notemate_reset.setObjectName("resetNotemate")
        self.notemate_reset.setAccessibleName("Reset the notemate's position")
        self.notemate_reset.clicked.connect(self.reset_notemate_place)
        self._notemate_rows += [
            self.kit.row(
                position, "Placement", control=self.corner_picker, found_by=NOTEMATE_PLACEMENT_TEXT
            ),
            self.kit.row(
                position,
                "Reset position",
                control=self.notemate_reset,
                found_by=NOTEMATE_RESET_TEXT,
            ),
        ]
        self.kit.refreshers.append(self._show_notemate)

    def _notemate_set_row(self, section: SettingsSection, state: State) -> NotemateSetRow:
        """A state's row: its Add… button, and below, its strip of pictures with Use as
        main and Remove (tasks 8.21, 8.22)."""
        label = NOTEMATE_STATE_TITLES[state]
        lower = label.casefold().replace(" pictures", "")
        add = QPushButton("Add…")
        add.setObjectName("addNotemate")
        add.setAccessibleName(f"Add a {lower} picture or a pack")
        add.clicked.connect(lambda: self.add_notemate_picture(state))
        strip = NotemateStrip(name=label)
        strip.picked.connect(lambda _index: self._show_notemate_buttons(state))
        strip.remove_asked.connect(lambda: self.remove_notemate_picture(state))
        strip.unreadable.connect(self._show_notemate_problems)
        idle = state is State.IDLE
        use_main = QPushButton("Use as main")
        use_main.setObjectName("useNotemateAsMain")
        use_main.setAccessibleName(f"Use the picked {lower} picture as the main one")
        use_main.clicked.connect(lambda: self.use_notemate_as_main(state))
        remove = QPushButton("Remove")
        remove.setObjectName("removeNotemate")
        remove.setAccessibleName(f"Remove the picked {lower} picture")
        remove.clicked.connect(lambda: self.remove_notemate_picture(state))
        hint = NOTEMATE_HINT_TEXT if idle else NOTEMATE_REACTION_HINT_TEXT
        holder = NotemateSet(strip, hint, (use_main, remove))
        row = self.kit.row(section, label, NOTEMATE_STATE_TEXTS[state], add)
        row.add_details(holder)
        built = NotemateSetRow(state, row, add, strip, holder, use_main, remove)
        self.notemate_sets[state] = built
        return built

    def _show_notemate(self) -> None:
        """Each state's row and its strip, and the rows that need a notemate."""
        prefs = self.prefs
        for state, built in self.notemate_sets.items():
            names = prefs.notemate_pictures(state)
            built.strip.set_paths([self.notemate_files.path(n) for n in names])
            built.panel.fit()
            built.row.set_details_open(bool(names))
            built.add.setEnabled(len(names) < add_limit(state))
            self._show_notemate_buttons(state)
        self._show_notemate_problems()
        self.corner_picker.set_corner(notemate.corner_of(prefs.notemate_place()))
        self.kit.set_description(
            self.notemate_show_row,
            NOTEMATE_SHOW_TEXT.format(keys=shortcuts.tip_keys("notemate")),
        )

    @Slot()
    def _show_notemate_problems(self) -> None:
        """What is wrong with a state's pictures, under its row, and the other rows greyed out
        with no notemate (the reactions too while they are off). Again when a picture turns
        out to be unreadable: they are opened on a thread."""
        prefs = self.prefs
        ok = False
        for state, built in self.notemate_sets.items():
            names = prefs.notemate_pictures(state)
            oks = built.strip.readable
            if state is State.IDLE:
                ok = bool(oks) and oks[0]
                broken = NOTEMATE_BROKEN_TEXT if names and not ok else ""
            else:
                broken = NOTEMATE_REACTION_BROKEN_TEXT if not all(oks) else ""
            if not broken and not all(oks):
                broken = NOTEMATE_VARIANT_BROKEN_TEXT
            problem = self._notemate_errors.get(state, "") or broken
            text = NOTEMATE_STATE_TEXTS[state]
            if state is not State.IDLE and not names:
                text = f"{text} {NOTEMATE_NO_PICTURES_TEXT}"
            self.kit.set_description(built.row, problem or text, warning=bool(problem))
        for row in self._notemate_rows:
            row.setEnabled(ok)
        reacting = ok and prefs.get(store.NOTEMATE_REACTIONS)
        for state in REACTIONS:
            self.notemate_sets[state].row.setEnabled(reacting)

    def _show_notemate_buttons(self, state: State = State.IDLE) -> None:
        built = self.notemate_sets[state]
        current = built.strip.current
        built.use_main.setEnabled(current > 0)
        built.remove.setEnabled(current >= 0)

    def _focus_notemate_set(self, state: State = State.IDLE) -> None:
        """The strip after an action on a picture; Add… once the set is empty."""
        built = self.notemate_sets[state]
        if built.strip.tiles:
            built.strip.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            built.add.setFocus(Qt.FocusReason.OtherFocusReason)

    def _keep_notemate_pictures(
        self, names: Sequence[str], current: int, state: State = State.IDLE
    ) -> None:
        """Keep ``names`` as ``state``'s set and pick ``current`` in its strip; copies no
        set uses any more are deleted, once the previews have let go of them."""
        self.prefs.set_notemate_pictures(names, state)
        self._show_notemate()
        built = self.notemate_sets[state]
        built.strip.set_current(current)
        self._show_notemate_buttons(state)
        self.notemate_files.prune(self.prefs.notemate_files_in_use())

    @Slot()
    def add_notemate_picture(self, state: State = State.IDLE) -> bool:
        """Ask for a picture and add it to ``state``'s set (the first Idle one is the main
        one, and shows the notemate), or a notemate pack (.zip, task 8.22) that fills
        every state's set. False if cancelled or it cannot be one: then its reason shows
        under the row and nothing else changes."""
        built = self.notemate_sets[state]
        chosen = self._ask_notemate_file(str(Path.home()))
        built.add.setFocus(Qt.FocusReason.OtherFocusReason)
        if not chosen:
            return False
        if Path(chosen).suffix.casefold() == ".zip":
            return self.add_notemate_pack(Path(chosen), state)
        try:
            name = self.notemate_files.choose(Path(chosen))
        except NotemateFileError as error:
            self._notemate_errors[state] = str(error)
            self._show_notemate()
            return False
        self._notemate_errors.pop(state, None)
        names = self.prefs.notemate_pictures(state)
        if state is State.IDLE and not names:
            self.prefs.set(store.NOTEMATE_SHOWN, True)
        if name not in names:
            names = (*names, name)
        self._keep_notemate_pictures(names, names.index(name), state)
        self._focus_notemate_set(state)
        return True

    def _ask_notemate_file(self, start: str) -> str:
        path, _filter = QFileDialog.getOpenFileName(
            self.screen, NOTEMATE_CHOOSE_TITLE, start, NOTEMATE_FILTER
        )
        return path

    def add_notemate_pack(self, path: Path, state: State = State.IDLE) -> bool:
        """Open the pack at ``path`` (Add… on ``state``'s row). If a state in it has
        pictures already, ask first: Replace them, Add to them, or Cancel. False if it
        cannot be read (its reason shows under the row) or the question is open."""
        try:
            pack = NotematePack(path)
        except PackError as error:
            self._notemate_errors[state] = problem_text(path.name, str(error))
            self._show_notemate()
            return False
        self._notemate_errors.pop(state, None)
        filled = [s for s in pack.plan.states() if self.prefs.notemate_pictures(s)]
        if not filled:
            self._fill_from_pack(pack, state, replace=True)
            return True
        names = [NOTEMATE_STATE_NAMES[s] for s in filled]
        listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
        verb = "has" if len(names) == 1 else "have"
        popup = ConfirmPopup(
            PACK_ASK_TITLE.format(name=path.name),
            PACK_ASK_TEXT.format(states=listed, verb=verb),
            "Replace them",
            danger=False,
            other_label="Add to them",
        )
        popup.setObjectName("notematePackPopup")
        self.notemate_pack_popup = popup

        answer: list[bool] = []
        popup.accepted.connect(lambda: answer.append(True))

        def closed() -> None:
            """Once the question is gone and the focus back on Add…: the pack's pictures
            go in (the strip then takes the focus), or the pack is let go."""
            if answer:
                self._fill_from_pack(pack, state, replace=not popup.chose_other)
            else:
                pack.close()

        show_popup(self.screen, popup).closed.connect(closed)
        return False

    def _fill_from_pack(self, pack: NotematePack, state: State, *, replace: bool) -> None:
        """Copy the pack's pictures into each state's set (after the ones there, unless
        ``replace``), checked as Add… checks one, up to each state's ``max_pictures``
        (40 for Idle, 4 for a reaction). Then say what
        was added and name everything skipped."""
        skipped: list[Skipped] = list(pack.plan.skipped)
        counts: dict[State, int] = {}
        sets: dict[State, list[str]] = {}
        try:
            for each, entries in pack.plan.sets.items():
                there = list(self.prefs.notemate_pictures(each))
                names = [] if replace else list(there)
                for entry in entries:
                    if len(names) >= max_pictures(each):
                        reason = OVER_CAP_REASON.format(
                            state=NOTEMATE_STATE_NAMES[each], count=max_pictures(each)
                        )
                        skipped.append(Skipped(entry.name, reason))
                        continue
                    data = pack.read(entry)
                    if data is None:
                        skipped.append(Skipped(entry.name, UNREADABLE_REASON))
                        continue
                    try:
                        name = self.notemate_files.choose_data(data, entry.name)
                    except NotemateFileError as error:
                        reason = str(error).removeprefix(f'"{entry.name}" ')
                        skipped.append(Skipped(entry.name, reason))
                        continue
                    if name not in names:
                        names.append(name)
                if not names:  # none of its pictures could be used: the set stays
                    names = there
                sets[each] = names
                counts[each] = len(names)
        finally:
            pack.close()
        if sets.get(State.IDLE) and not self.prefs.notemate_pictures():
            self.prefs.set(store.NOTEMATE_SHOWN, True)
        self.prefs.set_notemate_sets(sets)  # all at once: no copy pruned halfway
        self._show_notemate()
        for each in counts:
            self.notemate_sets[each].strip.set_current(0, emit=False)
            self._show_notemate_buttons(each)
        self.notemate_files.prune(self.prefs.notemate_files_in_use())
        self._focus_notemate_set(state)
        self._show_pack_report(counts, skipped)

    def _show_pack_report(self, counts: dict[State, int], skipped: Sequence[Skipped]) -> None:
        """What the pack added: each state's count, then every skipped entry and why."""
        added = ", ".join(
            f"{NOTEMATE_STATE_NAMES[s]} {n} picture{'s' if n != 1 else ''}"
            for s, n in counts.items()
        )
        text = f"{added}."
        if skipped:
            text += " Skipped:\n" + "\n".join(item.text() for item in skipped)
        popup = MessagePopup(PACK_DONE_TITLE, text)
        popup.setObjectName("notematePackReport")
        popup.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.notemate_pack_report = popup
        show_popup(self.screen, popup)

    @Slot()
    def remove_notemate_picture(self, state: State = State.IDLE) -> None:
        """Remove the picked picture (and its copy). The next one becomes the main one if
        it was; removing the last Idle one removes the notemate."""
        names = list(self.prefs.notemate_pictures(state))
        index = self.notemate_sets[state].strip.current
        if not 0 <= index < len(names):
            return
        self._notemate_errors.pop(state, None)
        del names[index]
        self._keep_notemate_pictures(names, min(index, len(names) - 1), state)
        self._focus_notemate_set(state)

    @Slot()
    def use_notemate_as_main(self, state: State = State.IDLE) -> None:
        """The picked picture becomes the main one; the old main one a variant."""
        names = list(self.prefs.notemate_pictures(state))
        index = self.notemate_sets[state].strip.current
        if not 0 < index < len(names):
            return
        names.insert(0, names.pop(index))
        self._keep_notemate_pictures(names, 0, state)
        self._focus_notemate_set(state)

    @Slot()
    def reset_notemate_place(self) -> None:
        self.prefs.set_notemate_place(notemate.DEFAULT_FRACTION)
        self.prefs.set(store.NOTEMATE_SIZE, notemate.DEFAULT_SIZE)
