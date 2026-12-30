"""What's new, shown under Settings > About (task 6.15): one entry per version, newest
first, worded for students. Each version's wrap-up task adds its entry, with the fixes made
outside a task (listed in that task's file) under "Fixes".

Only the current version is listed: each one's notes move to its GitHub release when the
next version's entry replaces it (1.3's are on the v1.3.0 release).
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
        "1.4",
        (
            "Link a heading in any note: type [[ and its name, or press Ctrl+K. A heading that is "
            "linked to shows where the links are.",
            "Highlight while you read, without pressing Edit first.",
            "Full screen for a note or a graph (F11).",
            "Bar, line and pie charts in a note, from your own numbers or from a table.",
            "Geometry diagrams: points, lines, circles and angles that stay joined when you move "
            "them.",
            "Graph sketcher: shade the area under a curve or between two, with its value. Paste "
            "points and draw their line of best fit, or add a normal curve.",
            "The Card box in the Workshop lists every flashcard and the day it comes back. Move "
            "cards to another day, pause them or start them again.",
            "A font of its own for Chinese, Japanese, Arabic and other languages, and for each "
            "notebook.",
            "The cards on the Notebooks screen are smaller and say more: how many notes there are, "
            "when they last changed, and initials you can choose. Large, in Settings > "
            "Appearance, brings the old size back.",
            "Importing is a small window over the notebook. Drop files on an open notebook and it "
            "starts at once.",
            "The review of an import sorts what was left out by reason, and restores a whole "
            "group at once.",
            "PDFs import better: numbered headings get the right level, tables with drawn lines "
            "become tables, and words cut at the end of a line are joined.",
            "Charts in PowerPoint and Word files become charts you can change.",
            "Notemate: Liveliness sets how often the extra pictures play.",
            "Long notes open faster, and the app starts faster.",
            "A calmer look with fewer boxes, and one set of sizes for text and corners.",
            "In a narrow window the list of notes closes by itself, to leave room for the note.",
            "The search bar in Settings works like the one in a note.",
            "If something goes wrong, the app says so and writes it to errors.log, on your "
            "computer only.",
            "The Getting started guide is rewritten, with pictures.",
        ),
        (
            "Pictures on a concept map stay when you delete the note they came from. Before, they "
            "were lost.",
            "Restoring an old version of a note no longer fails after you made a flashcard while "
            "reading.",
            "When something can't be saved, the app now says so everywhere.",
            "Edit and Done keep your place in the note. After scrolling they used to jump away.",
            "The LaTeX of a graph that runs off the page, such as e^x or 1/x, now compiles.",
            "Words with ff, fi or fl in a PDF are no longer broken in two.",
            "Pictures inside SmartArt in PowerPoint and Word files are no longer lost.",
            "Markdown export: rows after a table and formulas with a backtick come out right.",
            "The app no longer freezes for a moment after it starts or after a change of theme.",
            "Settings no longer freezes with a notemate pack of large pictures.",
            "Names of settings are no longer grey, as if they were switched off.",
            "Buttons and settings are no longer cut off in a small window, and Customise is no "
            "longer squashed.",
            "After deleting a notebook, the keyboard still works.",
            "The end of a review no longer counts the cards of Getting started.",
        ),
    ),
)


def release_text(release: Release) -> str:
    """A release as plain text: a line per feature, then the fixes."""
    lines = [f"• {feature}" for feature in release.features]
    if release.fixes:
        lines += ["", "Fixes", *(f"• {fix}" for fix in release.fixes)]
    return "\n".join(lines)
