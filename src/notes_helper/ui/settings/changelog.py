"""What's new, shown under Settings > About (task 6.15): one entry per version, newest
first, worded for students. Each version's wrap-up task adds its entry, with the fixes made
outside a task (listed in that task's file) under "Fixes".

Only the current version is listed: each one's notes move to its GitHub release when the
next version's entry replaces it (1.2's are on the v1.2.0 release).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class Release:
    version: str
    features: tuple[str, ...]
    fixes: tuple[str, ...] = ()


CHANGELOG: Final[tuple[Release, ...]] = (
    Release(
        "1.3",
        (
            "Import PowerPoint (.pptx) and Word (.docx) files, also together with PDFs.",
            "Scanned PDFs import too: their text is read from the pictures, offline, in "
            "English and Chinese.",
            "An import is saved at once and the new note opens. To check it first, turn on "
            "Review before saving in Settings > Import.",
            "Crop part of a PDF page into your note, as a picture or as text (Ctrl+Shift+R).",
            "Link the note and the PDF in Split, so they scroll together (Ctrl+Shift+L), and "
            "link a row to a PDF page yourself.",
            "The Workshop: a new screen for studying, below Notebooks on the left edge.",
            "Flashcards made from your notes (Ctrl+Shift+D), with review dates that adapt to "
            "you, drills, and Reschedule for a heavy week or an exam.",
            "Concept maps: lay out rows from your notes on a board and join them up.",
            "Graph sketcher: draw graphs from equations, with sliders or LaTeX, and put them in "
            "a note.",
            "Callouts: a coloured box for a note, definition, tip, important point or warning.",
            "Search every note at once from the Notebooks screen (Ctrl+Shift+F).",
            "Bookmark notebooks to keep them first, and tag them to filter the list.",
            "Notemate: an animated picture that keeps you company, with reactions as you type, "
            "save or rest.",
            "Tables: drag a column's width, start a new line in a cell with Shift+Enter, and "
            "scroll wide tables sideways. Large tables are faster.",
            "Ctrl+Shift+1 to 4 change a row to a chapter, heading, block or line.",
            "Leaving a note saves it. Undo and version history are the ways back, so Cancel "
            "and the Autosave setting are gone.",
            "Imports start inside a notebook, so there is no setting for where they go.",
            "The bar above a note has fewer buttons and fits narrow windows, and the edit bar "
            "stays on one row.",
            "Two new styles, Citrus and Grimoire, replace Catppuccin and Tokyo Night. A new look "
            "spreads over the app like ink.",
        ),
        (
            "Typing after joining or indenting a row no longer hides the text or draws it over "
            "the rows below.",
            "Enter on the last row no longer flashes a second new row.",
            "Changing the style, Light / Dark or the accent no longer freezes the app for a "
            "second.",
            "In Split, the gap between the note and the PDF is no longer too wide.",
            "Selected text in name and search fields can be read in the light styles.",
            "Notebook names no longer lose their end while there is room for them.",
            "The filter button no longer covers the search box in a narrow window.",
            "An empty notebook no longer shows a dark square in its panel.",
            "Drop-down lists have an arrow, and menus and name fields have even round corners.",
            "Dates look the same everywhere, and long reading times show hours.",
            "The app writes “colour” everywhere, and searching Settings finds either spelling.",
            "The fold arrows in Settings are easier to click.",
            "Screen readers can name Home's search box and the import screen's fields.",
        ),
    ),
)


def release_text(release: Release) -> str:
    """A release as plain text: a line per feature, then the fixes."""
    lines = [f"• {feature}" for feature in release.features]
    if release.fixes:
        lines += ["", "Fixes", *(f"• {fix}" for fix in release.fixes)]
    return "\n".join(lines)
