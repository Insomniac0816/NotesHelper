"""Line icons drawn from small SVG templates, in any theme colour.

Each icon is a 24 x 24 stroke drawing; ``icon(name, colour)`` renders it sharp at 1x and
2x. Colours are passed in from theme tokens, so icons follow Dark and Light.
"""

from __future__ import annotations

import math
from functools import cache
from importlib.resources import files
from typing import Final

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


def _gear_path() -> str:
    """An eight-tooth gear outline around a small circle."""
    points = []
    teeth = 8
    for i in range(teeth * 4):
        angle = 2 * math.pi * (i - 0.5) / (teeth * 4)
        radius = 9.5 if i % 4 in (0, 1) else 7.2
        points.append(f"{12 + radius * math.cos(angle):.2f},{12 + radius * math.sin(angle):.2f}")
    return f'<polygon points="{" ".join(points)}"/><circle cx="12" cy="12" r="3"/>'


_SHAPES: Final[dict[str, str]] = {
    "home": '<path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-6h-5v6H5a1 1 0 0 1-1-1z"/>',
    "settings": _gear_path(),
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.4-4.4"/>',
    "filter": '<path d="M4 5h16l-6.2 7.4V19l-3.6-1.8v-4.8z"/>',
    "more": (
        '<circle cx="12" cy="5.5" r="1.1" fill="C"/><circle cx="12" cy="12" r="1.1" fill="C"/>'
        '<circle cx="12" cy="18.5" r="1.1" fill="C"/>'
    ),
    "rename": '<path d="M15.5 4.5l4 4L9 19H5v-4z"/><path d="m13.5 6.5 4 4"/>',
    "image": (
        '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="9.5" r="1.6"/>'
        '<path d="m20.5 15.5-4.5-4.5-9 8.5"/>'
    ),
    "duplicate": (
        '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/>'
        '<path d="M15.5 8.5V6.5a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>'
    ),
    "delete": (
        '<path d="M4.5 6.5h15"/><path d="M9.5 6.5V4.5h5v2"/>'
        '<path d="M6.5 6.5l1 13h9l1-13"/><path d="M10.5 10.5v6M13.5 10.5v6"/>'
    ),
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "close": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "upload": (
        '<path d="M12 15V4.5"/><path d="m7.5 9 4.5-4.5L16.5 9"/>'
        '<path d="M4.5 15v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3"/>'
    ),
    "export": (
        '<path d="M12 4.5V15"/><path d="m7.5 10.5 4.5 4.5 4.5-4.5"/>'
        '<path d="M4.5 15v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3"/>'
    ),
    "back": '<path d="M19 12H5"/><path d="m11 6-6 6 6 6"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "edit": '<path d="M15.5 4.5l4 4L9 19H5v-4z"/><path d="m13.5 6.5 4 4"/>',
    "undo": '<path d="M9 13.5 4.5 9 9 4.5"/><path d="M4.5 9h10a5 5 0 0 1 0 10H11"/>',
    "redo": '<path d="m15 13.5 4.5-4.5L15 4.5"/><path d="M19.5 9h-10a5 5 0 0 0 0 10H13"/>',
    "chevron_right": '<path d="m9.5 6 6 6-6 6"/>',
    "chevron_down": '<path d="m6 9.5 6 6 6-6"/>',
    "match_previous": '<path d="M12 7.5 17.5 16h-11z" fill="C"/>',
    "match_next": '<path d="M6.5 8h11L12 16.5z" fill="C"/>',
    "sidebar_close": (
        '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9 4.5v15"/>'
        '<path d="m15.5 9.5-2.5 2.5 2.5 2.5"/>'
    ),
    "sidebar_open": (
        '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9 4.5v15"/>'
        '<path d="m13 9.5 2.5 2.5-2.5 2.5"/>'
    ),
    "collapse_all": '<path d="m7.5 4 4.5 4.5L16.5 4"/><path d="m7.5 20 4.5-4.5 4.5 4.5"/>'
    '<path d="M5 12h14"/>',
    "expand_all": '<path d="m7.5 8.5 4.5-4.5 4.5 4.5"/><path d="m7.5 15.5 4.5 4.5 4.5-4.5"/>'
    '<path d="M5 12h14"/>',
    "indent": '<path d="M4 12h11"/><path d="m11 8 4 4-4 4"/><path d="M20 5v14"/>',
    "outdent": '<path d="M20 12H9"/><path d="m13 8-4 4 4 4"/><path d="M4 5v14"/>',
    "move_under": '<path d="M6 4v7.5a3 3 0 0 0 3 3h10"/><path d="m15 10.5 4 4-4 4"/>',
    "palette": (
        '<path d="M12 4a8 8 0 1 0 0 16c1.2 0 1.8-.8 1.8-1.7 0-1.3-1-1.6-1-2.6'
        ' 0-.9.7-1.5 1.6-1.5H17a3 3 0 0 0 3-3C20 7.3 16.4 4 12 4z"/>'
        '<circle cx="8" cy="11" r="1"/><circle cx="10.5" cy="7.8" r="1"/>'
        '<circle cx="14.5" cy="8" r="1"/>'
    ),
}

NAMES: Final = frozenset(_SHAPES)


def svg(name: str, colour: str, stroke: float = 1.8) -> str:
    """The SVG text of icon ``name`` drawn in ``colour``."""
    body = _SHAPES[name].replace('fill="C"', f'fill="{colour}"')
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"'
        f' stroke="{colour}" stroke-width="{stroke}" stroke-linecap="round"'
        f' stroke-linejoin="round">{body}</svg>'
    )


def render(svg_text: str, size: int, ratio: float = 1.0) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg_text.encode()))
    pixmap = QPixmap(round(size * ratio), round(size * ratio))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, pixmap.width(), pixmap.height()))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


@cache
def icon(name: str, colour: str, size: int = 20) -> QIcon:
    """Icon ``name`` in ``colour`` (``#rrggbb``), sharp on normal and high-DPI screens."""
    text = svg(name, colour)
    result = QIcon()
    for ratio in (1.0, 2.0):
        result.addPixmap(render(text, size, ratio))
    return result


def logo(size: int, ratio: float = 2.0) -> QPixmap:
    """The app logo (``assets/logo.svg``, from ``docs/design/Logo.svg``): a stack of books on
    a cream tile. It keeps its own colours in every theme."""
    text = files("notes_helper.ui").joinpath("assets", "logo.svg").read_text(encoding="utf-8")
    return render(text, size, ratio)
