"""Which files a note can be imported from (task 8.5): PDF, PowerPoint and Word. Must not
import Qt.

The type is told from the name's ending, for a file being chosen and for the original kept with
a note (``Note.source_file``) alike. Only a PDF has pages the app can show.
"""

from __future__ import annotations

from pathlib import PurePath
from typing import Final

PDF: Final = ".pdf"
PPTX: Final = ".pptx"
DOCX: Final = ".docx"
IMPORTABLE: Final = (PDF, PPTX, DOCX)
# The formats before 2007 and the ones to save them as.
_OLDER: Final = {".ppt": ("PowerPoint", PPTX), ".doc": ("Word", DOCX)}

DIALOG_FILTER: Final = "Lecture files (*.pdf *.pptx *.docx)"
CANNOT_IMPORT_MESSAGE: Final = (
    "Only PDF, PowerPoint (.pptx) and Word (.docx) files can be imported."
)


def suffix(name: str | PurePath) -> str:
    return PurePath(name).suffix.lower()


def is_pdf(name: str | PurePath) -> bool:
    return suffix(name) == PDF


def can_import(name: str | PurePath) -> bool:
    return suffix(name) in IMPORTABLE


def why_not(name: str | PurePath) -> str:
    """Why a file that cannot be imported cannot, and what to do about it."""
    older = _OLDER.get(suffix(name))
    if older is None:
        return CANNOT_IMPORT_MESSAGE
    program, newer = older
    return (
        f"This is an older {program} file ({suffix(name)}). Save it as {newer} in {program} "
        "first, then import that."
    )
