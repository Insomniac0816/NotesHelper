"""The font family note text is drawn in (task 6.11): one app-wide choice, from the fonts
installed on this computer. No fonts are bundled. A family that is no longer installed
counts as the default (the app's own font), so an old settings file never breaks a note.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtGui import QFontDatabase

# Shown beside the font list (6.15) so the student sees Latin and CJK in the family.
PREVIEW_TEXT: Final = "Lecture notes 1.2 — 講義筆記 講義ノート 강의 노트"


def installed_families() -> list[str]:
    """The font families installed on this computer, sorted, private ones left out."""
    families = (f for f in QFontDatabase.families() if not QFontDatabase.isPrivateFamily(f))
    return sorted(set(families), key=str.casefold)


def resolve_family(name: str) -> str | None:
    """``name`` if it is installed, else None: draw notes in the default font."""
    name = name.strip()
    if not name or not QFontDatabase.hasFamily(name):
        return None
    return name
