"""What's new, shown under Settings > About (task 6.15): one entry per version, newest
first, worded for students. Each version's wrap-up task adds its entry, with the fixes made
outside a task (listed in that task's file) under "Fixes".

Only the current version is listed: each one's notes move to its GitHub release when the
next version's entry replaces it (1.1's are on the v1.1.0 release).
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
)


def release_text(release: Release) -> str:
    """A release as plain text: a line per feature, then the fixes."""
    lines = [f"• {feature}" for feature in release.features]
    if release.fixes:
        lines += ["", "Fixes", *(f"• {fix}" for fix in release.fixes)]
    return "\n".join(lines)
