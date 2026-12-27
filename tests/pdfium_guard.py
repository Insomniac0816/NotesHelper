"""Every pdfium call must hold ``PDFIUM_LOCK`` (task 9.20): two at once damage the app's memory,
and the crash comes later, somewhere else. ``conftest.py`` fails the test that breaks the rule."""

from __future__ import annotations

import traceback
from collections.abc import Callable
from typing import Any, Final

import pypdfium2.raw as raw

from notes_helper.importer.render import PDFIUM_LOCK

unlocked: Final[list[str]] = []  # the calls made without the lock, and from where
_held: Final[Callable[[], bool]] = getattr(PDFIUM_LOCK, "_is_owned")  # noqa: B009 (not typed)


def _watched(name: str, function: Callable[..., Any]) -> Callable[..., Any]:
    def call(*args: Any) -> Any:
        if not _held():
            own = [f for f in traceback.extract_stack() if "site-packages" not in f.filename]
            where = own[-2] if len(own) > 1 else own[-1]  # the last is this function
            unlocked.append(f"{name} from {where.filename}:{where.lineno}")
        return function(*args)

    return call


def install() -> None:
    """Watch all of pdfium, on every thread. pypdfium2 looks its functions up at each call."""
    for name, value in list(vars(raw).items()):
        if name.startswith(("FPDF", "FORM", "FSDK")) and type(value).__name__ == "_FuncPtr":
            setattr(raw, name, _watched(name, value))
