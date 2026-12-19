"""What's new, shown under Settings > About (task 6.15): one entry per version, newest
first, worded for students. Each version's wrap-up task adds its entry, with the fixes made
outside a task (listed in that task's file) under "Fixes".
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
        "1.2",
        (
            "Subscripts and superscripts: imported as they are (H₂O, x²), and typed with "
            "Ctrl+= and Ctrl+Shift+=.",
            "Equations that plain text cannot hold import as a picture from the page, with "
            "their text as a searchable caption.",
            "Symbol picker: Greek letters, maths symbols and arrows (Ctrl+Shift+G), or type "
            "a LaTeX name such as \\sigma.",
            "Formulas are drawn in a maths font, as in LaTeX; type $x^2$ to make one.",
            "Typed equations: write LaTeX and see it drawn on its own row (Ctrl+Shift+Q), "
            "with a LaTeX guide in Getting started.",
            "Import several PDFs at once, each as its own note.",
            "Export a note as a PDF, with its colours, highlights, tables and equations.",
            "Eight colour styles, each light and dark, with an accent colour, and themes "
            "imported from VS Code, base16 and more.",
            "Customise: tint the panels and choose the text colour; a colour for each "
            "notebook card.",
            "Home wallpaper rotation: a new picture each time, or a slideshow.",
            "A brush button on the Notebooks screen opens the look settings.",
            "Short animations show what changed, with an Interface motion setting.",
            "Pop-ups, menus and tooltips match the app's style.",
            "Copy the Getting started notebook to your own notebooks.",
            "Report a problem or request a feature from Settings > About.",
            "Editing long notes, opening them and closing Settings are faster.",
        ),
        (
            "With continuous scrolling, a page late in the PDF no longer turns into the last "
            "page when switching from PDF only to Split or zooming out, so the note no longer "
            "jumps to its end.",
            "Right-click menus in text boxes (a table cell, a line, a note's name) no longer "
            "show black.",
        ),
    ),
    Release(
        "1.1",
        (
            "Version history: every Save keeps a version of the note to read or restore, "
            "and you can name the ones to keep.",
            "Focus mode: show only one part of a note, with a path bar to step back out.",
            "Outline: a note's chapters and headings in the sidebar, to jump around.",
            "Bold, italic, code and formulas inside a line.",
            "Copy, cut and paste rows, with everything under them, into any note.",
            "Quick insert keys for chapters, headings, blocks, lines, pictures and tables; "
            "typing # and a space makes a heading.",
            "Dragging rows is easier to aim, and moving sideways picks the level.",
            "Next and Previous buttons at the end of a note.",
            "Tables.",
            "Undo goes back past a Save.",
            "Choose the font of your notes.",
            "Switching between the note and the PDF keeps you on the same page.",
            "A pasted picture goes into the selected block.",
            "Move around a zoomed PDF page with the mouse: Shift+wheel, and the middle "
            "button to autoscroll or drag.",
            "Highlights in five colours.",
            "Study mode: hide highlights and fill them in to test yourself.",
            "Turn any line into a pill, or a pill back into plain text.",
            "Settings look like a notebook, with a search bar to find any setting.",
        ),
        (
            "A notebook reopens on the note you left it on, with Where I left off "
            "(it always opened the first note).",
            "Long Chinese, Japanese or Korean paragraphs no longer lose their last line in "
            "edit mode.",
            "Starting to edit no longer shifts the text by half a pixel, and a character or "
            "the cursor at the right edge is no longer cut off.",
            "Show tips again now says where the tips will show, instead of seeming to do nothing.",
            "The taskbar always shows the app's logo, never a blank program icon on a slow "
            "start (Windows).",
        ),
    ),
)


def release_text(release: Release) -> str:
    """A release as plain text: a line per feature, then the fixes."""
    lines = [f"• {feature}" for feature in release.features]
    if release.fixes:
        lines += ["", "Fixes", *(f"• {fix}" for fix in release.fixes)]
    return "\n".join(lines)
