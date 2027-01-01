"""The categories of Settings that are only rows, each with its setting: Reader, Flashcards,
Editor and Import."""

from __future__ import annotations

from typing import Final

from PySide6.QtWidgets import (
    QLabel,
    QVBoxLayout,
)

from notes_helper.ui.settings import store
from notes_helper.ui.settings.controls import (
    PercentField,
)
from notes_helper.ui.settings.page_kit import Page, Steps

WATERMARK_TEXT: Final = "Marks and credit lines repeated on every page."
HEADERS_TEXT: Final = "Lines repeated at the top or bottom of each page."
PAGE_NUMBERS_TEXT: Final = "The number printed on each page."
CONTENTS_TEXT: Final = "Contents, Outline or Agenda pages."
SPEAKER_NOTES_TEXT: Final = "The notes written under PowerPoint slides."
REVIEW_TEXT: Final = "Check each import, and restore what was left out, before it becomes a note."
CLEANUP_NOTE: Final = (
    "The new note says how many items were left out. Crop anything you miss from its original "
    "PDF, copy it from an original PowerPoint or Word file, or turn on Review before saving to "
    "restore items yourself. A type that is off stays in the note."
)


DRILLS_TITLE: Final = "Drills count towards the schedule"  # task 8.8
DRILLS_TEXT: Final = (
    "Off: cards that are not due keep their dates, so a drill is only practice. On: every "
    "answer sets a new date. Cards that are due always count."
)

# Task 8.18: how cards are scheduled.
NEW_CARDS_TITLE: Final = "New cards a day"
NEW_CARDS_TEXT: Final = "For each notebook, so a big chapter does not all arrive at once."
REVIEWS_TITLE: Final = "Reviews a day"
REVIEWS_TEXT: Final = (
    "Cards you have learnt, for each notebook. The most overdue come first; the rest wait "
    "for the next day. New cards don't count."
)
RETENTION_TITLE: Final = "How well to remember"
RETENTION_TEXT: Final = (
    "The share of cards you should still know when they come back. Higher means more reviews. "
    "Dates already set stay; each card follows from its next answer."
)
LONGEST_WAIT_TITLE: Final = "Longest wait"
LONGEST_WAIT_TEXT: Final = "The most time before a card comes back, however well you know it."
WAIT_NAMES: Final = {
    30: "1 month",
    90: "3 months",
    180: "6 months",
    365: "1 year",
    730: "2 years",
    1825: "5 years",
}
GRADE_DATES_TITLE: Final = "Next date on the grade buttons"
GRADE_DATES_TEXT: Final = "Missed, Hard, Good and Easy each show when the card would come back."
CARD_ORDER_TITLE: Final = "Order of the cards"
CARD_ORDER_TEXT: Final = (
    "Most overdue first, with new cards last, or learnt and new cards mixed. For drills too."
)


class ReaderPage(Page):
    """How a note reads, opens and is searched, its PDF, and study mode."""

    def build(self, layout: QVBoxLayout) -> Steps:
        text = self.kit.section(layout, "Text")
        self.kit.row(
            text,
            "Line spacing",
            control=self.kit.segmented(
                store.LINE_SPACING,
                [
                    (store.LineSpacing.COMPACT, "Compact"),
                    (store.LineSpacing.COMFORTABLE, "Comfortable"),
                ],
                "Line spacing",
            ),
            found_by="Room between the lines of a note.",
        )
        self.kit.row(
            text,
            "Reader width",
            control=self.kit.segmented(
                store.READER_WIDTH,
                [(store.ReaderWidth.NARROW, "Narrow"), (store.ReaderWidth.WIDE, "Wide")],
                "Reader width",
            ),
            found_by="Narrow keeps lines short and easy to read on a wide window.",
        )
        yield
        page = self.kit.section(layout, "Layout")
        self.kit.row(
            page,
            "Chapter sidebar",
            "Choose its starting state when you open a notebook.",
            self.kit.combo(
                store.SIDEBAR_START,
                [
                    (store.SidebarStart.EXPANDED, "Expanded"),
                    (store.SidebarStart.COLLAPSED, "Collapsed"),
                    (store.SidebarStart.LAST, "As I left it"),
                ],
                "Chapter sidebar",
            ),
        )
        self.kit.row(
            page,
            "Page tags",
            "The page or slide number beside each line.",
            self.kit.segmented(
                store.PAGE_TAGS,
                [
                    (store.PageTags.HOVER, "On hover"),
                    (store.PageTags.ALWAYS, "Always"),
                    (store.PageTags.NEVER, "Never"),
                ],
                "Page tags",
            ),
        )
        yield
        opening = self.kit.section(layout, "Opening notes")
        self.kit.row(
            opening,
            "Open notes at",
            control=self.kit.combo(
                store.OPEN_AT,
                [
                    (store.OpenAt.FIRST_CHAPTER, "The first chapter"),
                    (store.OpenAt.LAST_PLACE, "Where I left off"),
                ],
                "Open notes at",
            ),
            found_by="Start at the first chapter, or where you stopped reading.",
        )
        self.kit.row(
            opening,
            "Remember collapsed sections",
            control=self.kit.toggle(store.REMEMBER_COLLAPSED, "Remember collapsed sections"),
            found_by="Off opens every note fully expanded.",
        )
        yield
        yield from self._build_reader_v11(layout)

    def _build_reader_v11(self, layout: QVBoxLayout) -> Steps:
        """The Reader sections of v1.1's features (task 6.15)."""
        focus = self.kit.section(layout, "Focus mode")
        self.kit.row(
            focus,
            "Show the path bar",
            "The bar above a focused part of a note, with the way back out. "
            "Step out still works without it.",
            self.kit.toggle(store.SHOW_BREADCRUMB, "Show the path bar"),
        )
        self.kit.row(
            focus,
            "Search in focus mode",
            "Find only in the focused part, or in the whole note (leaves focus mode).",
            self.kit.segmented(
                store.HOIST_SEARCH,
                [
                    (store.HoistSearch.BRANCH, "This part"),
                    (store.HoistSearch.WHOLE, "Whole note"),
                ],
                "Search in focus mode",
            ),
        )
        yield
        outline = self.kit.section(layout, "Outline", titled=False)
        self.kit.row(
            outline,
            "Outline depth",
            control=self.kit.combo(
                store.OUTLINE_DEPTH,
                [
                    (store.OutlineDepth.CHAPTERS, "Chapters only"),
                    (store.OutlineDepth.ONE, "Chapters + 1 heading level"),
                    (store.OutlineDepth.TWO, "Chapters + 2 heading levels"),
                    (store.OutlineDepth.THREE, "Chapters + 3 heading levels"),
                    (store.OutlineDepth.ALL, "All levels"),
                ],
                "Outline depth",
            ),
            found_by="How deep the sidebar outline goes. Deeper headings stay in the note.",
        )
        yield
        pdf = self.kit.section(layout, "Original PDF")
        self.kit.row(
            pdf,
            "Same page when switching views",
            "The note and the PDF open where the other side was. Off: each keeps its place.",
            self.kit.toggle(store.SYNC_VIEWS, "Same page when switching views"),
        )
        self.kit.row(
            pdf,
            "Linked scrolling in Split",
            "Scroll the note or the PDF and the other follows. The Link button in Split "
            "turns it on and off too.",
            self.kit.toggle(store.LINK_SCROLL, "Linked scrolling in Split"),
        )
        self.kit.row(
            pdf,
            "Middle-drag moves the page",
            "Hold the middle button and drag to move a zoomed page. A click still "
            "starts autoscroll.",
            self.kit.toggle(store.PDF_DRAG_PAN, "Middle-drag moves the page"),
        )
        yield
        study = self.kit.section(layout, "Study mode")
        self.kit.row(
            study,
            "Blank length",
            "The same width for every blank, so it gives nothing away, or as long as the answer.",
            self.kit.segmented(
                store.BLANK_LENGTH,
                [
                    (store.BlankLength.FIXED, "Same width"),
                    (store.BlankLength.ANSWER, "Answer length"),
                ],
                "Blank length",
            ),
        )
        self.kit.row(
            study,
            "Accept one typo",
            "On answers of 6 letters or more, one wrong, missing or extra letter still "
            "counts as right.",
            self.kit.toggle(store.STUDY_TYPOS, "Accept one typo"),
        )


class FlashcardsPage(Page):
    """How many cards a day, when they come back, and in what order."""

    def build(self, layout: QVBoxLayout) -> Steps:
        amount = self.kit.section(layout, "Each day")
        self.kit.row(
            amount,
            NEW_CARDS_TITLE,
            NEW_CARDS_TEXT,
            self.kit.combo(
                store.NEW_CARDS,
                [(n, f"{n} cards") for n in store.NEW_CARD_CHOICES],
                NEW_CARDS_TITLE,
            ),
        )
        self.kit.row(
            amount,
            REVIEWS_TITLE,
            REVIEWS_TEXT,
            self.kit.combo(
                store.REVIEWS,
                [*((n, f"{n} cards") for n in store.REVIEW_CHOICES), (0, "No limit")],
                REVIEWS_TITLE,
            ),
        )
        yield
        schedule = self.kit.section(layout, "Schedule")
        share = PercentField(store.MAX_RETENTION, RETENTION_TITLE, bottom=store.MIN_RETENTION)
        share.slider.setPageStep(5)
        share.changed.connect(lambda number: self.prefs.set(store.CARD_RETENTION, number))
        self.kit.refreshers.append(lambda: share.set_value(self.prefs.get(store.CARD_RETENTION)))
        self.kit.controls[store.CARD_RETENTION.key] = share
        self.kit.row(schedule, RETENTION_TITLE, RETENTION_TEXT, share)
        self.kit.row(
            schedule,
            LONGEST_WAIT_TITLE,
            control=self.kit.combo(
                store.LONGEST_WAIT,
                [(days, WAIT_NAMES[days]) for days in store.WAIT_CHOICES],
                LONGEST_WAIT_TITLE,
            ),
            found_by=LONGEST_WAIT_TEXT,
        )
        yield
        session = self.kit.section(layout, "Reviews and drills")
        self.kit.row(
            session,
            CARD_ORDER_TITLE,
            CARD_ORDER_TEXT,
            self.kit.segmented(
                store.CARD_ORDER,
                [
                    (store.CardOrder.OVERDUE, "Overdue first"),
                    (store.CardOrder.MIXED, "Mixed"),
                ],
                CARD_ORDER_TITLE,
            ),
        )
        self.kit.row(
            session,
            GRADE_DATES_TITLE,
            control=self.kit.toggle(store.GRADE_DATES, GRADE_DATES_TITLE),
            found_by=GRADE_DATES_TEXT,
        )
        toggle = self.kit.toggle(store.DRILLS_COUNT, DRILLS_TITLE)
        self.kit.row(session, DRILLS_TITLE, DRILLS_TEXT, toggle)


class EditorPage(Page):
    """Selecting, deleting and typing in edit mode."""

    def build(self, layout: QVBoxLayout) -> Steps:
        blocks = self.kit.section(layout, "Blocks")
        self.kit.row(
            blocks,
            "Show block handles",
            control=self.kit.toggle(store.DRAG_HANDLES, "Show block handles"),
            found_by="Show drag handles beside editable blocks.",
        )
        self.kit.row(
            blocks,
            "Select whole blocks",
            "Selecting a heading highlights its subtopics too, so you see what a move "
            "carries. Text edits still change only the rows you select.",
            self.kit.toggle(store.SELECT_BLOCKS, "Select whole blocks"),
        )
        self.kit.row(
            blocks,
            "Confirm before deleting blocks",
            control=self.kit.toggle(store.CONFIRM_DELETE, "Confirm before deleting blocks"),
            found_by=(
                "Ask before Remove line and Drop block. Deleting a note or notebook can't be "
                "undone, so it always asks."
            ),
        )
        yield
        keyboard = self.kit.section(layout, "Keyboard")
        self.kit.row(
            keyboard,
            "Escape leaves the rows",
            "Off: Escape stops typing, then clears the selection. On: a third Escape also "
            "takes the focus off the rows.",
            self.kit.toggle(store.ESCAPE_LEAVES_ROWS, "Escape leaves the rows"),
        )
        self.kit.row(
            keyboard,
            "Type maths as in LaTeX",
            "Typing \\sigma, \\int or \\to then a space makes σ, ∫ or →, and $x+1$ "  # noqa: RUF001
            "makes a formula. Turn it off if you write backslashes or dollar signs in "
            "notes. Code is never changed.",
            self.kit.toggle(store.SYMBOL_NAMES, "Type maths as in LaTeX"),
        )


class ImportPage(Page):
    """What an import leaves out, and the review before saving."""

    def build(self, layout: QVBoxLayout) -> Steps:
        cleanup = self.kit.section(layout, "Cleanup")
        for setting, title, description, found_by in (
            (store.REMOVE_WATERMARKS, "Remove watermarks", WATERMARK_TEXT, ""),
            (store.REMOVE_HEADERS, "Remove headers and footers", "", HEADERS_TEXT),
            (store.REMOVE_PAGE_NUMBERS, "Remove page numbers", "", PAGE_NUMBERS_TEXT),
            (store.REMOVE_CONTENTS, "Remove the table of contents", "", CONTENTS_TEXT),
            (store.REMOVE_SPEAKER_NOTES, "Remove speaker notes", "", SPEAKER_NOTES_TEXT),
        ):
            self.kit.row(
                cleanup, title, description, self.kit.toggle(setting, title), found_by=found_by
            )
        note = QLabel(CLEANUP_NOTE)
        note.setObjectName("sectionNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        yield
        review = self.kit.section(layout, "Review", titled=False)
        title = "Review before saving"
        self.kit.row(review, title, REVIEW_TEXT, self.kit.toggle(store.REVIEW_IMPORTS, title))
