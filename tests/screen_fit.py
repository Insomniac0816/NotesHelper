"""Skip a layout test when the test window could not get the size it asked for.

Some test machines have a small screen (GitHub's Apple silicon Mac runners), and the
window manager shrinks a window to fit it. A test that measures widths or shares of a
1500 px window then measures something else, so it is skipped there and says why."""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QWidget


def needs_window(widget: QWidget, width: int, height: int) -> None:
    window = widget.window()
    if window.width() < width or window.height() < height:
        pytest.skip(
            f"the screen is too small: the window is {window.width()}x{window.height()},"
            f" the test needs {width}x{height}"
        )
