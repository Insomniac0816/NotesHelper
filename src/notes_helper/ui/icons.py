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
    "globe": (  # fonts for other languages (task 9.7)
        '<circle cx="12" cy="12" r="8.5"/><ellipse cx="12" cy="12" rx="3.8" ry="8.5"/>'
        '<path d="M3.5 12h17"/>'
    ),
    "home": '<path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-6h-5v6H5a1 1 0 0 1-1-1z"/>',
    "settings": _gear_path(),
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.4-4.4"/>',
    "filter": '<path d="M4 5h16l-6.2 7.4V19l-3.6-1.8v-4.8z"/>',
    "more": (
        '<circle cx="12" cy="5.5" r="1.1" fill="C"/><circle cx="12" cy="12" r="1.1" fill="C"/>'
        '<circle cx="12" cy="18.5" r="1.1" fill="C"/>'
    ),
    # Three dots in a row: the edit bar's tools that do not fit in it (task 8.30).
    "more_tools": (
        '<circle cx="5.5" cy="12" r="1.1" fill="C"/><circle cx="12" cy="12" r="1.1" fill="C"/>'
        '<circle cx="18.5" cy="12" r="1.1" fill="C"/>'
    ),
    # A colour in a menu, and "no colour" (task 8.30).
    "dot": '<circle cx="12" cy="12" r="7" fill="C"/>',
    "no_colour": '<rect x="4.5" y="4.5" width="15" height="15" rx="3"/><path d="m5.5 18.5 13-13"/>',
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
    # "Add distribution" in the graph sketcher (tasks 9.24 and 10.4) and what is in its list.
    "normal_curve": (
        '<path d="M3 19c5 0 5.5-13 9-13s4 13 9 13"/>'
        '<path d="M12 10.5V19" stroke-dasharray="1.5 3"/>'
    ),
    "bars": (
        '<path d="M3 19.5h18"/>'
        '<path d="M5.5 19v-4M9.8 19V9M14.2 19V6M18.5 19v-7" stroke-width="2.6"/>'
    ),
    "t_curve": (
        '<path d="M2.5 18c5.5-1 6-12 9.5-12s4 11 9.5 12"/>'
        '<path d="M2.5 19.8h19" stroke-width="1.2"/>'
    ),
    "chi_curve": '<path d="M3.5 19c1.5-7 2.5-12.5 5-12.5 3.5 0 4 11 12.5 12"/>',
    "crop": '<path d="M7 3v14h14"/><path d="M3 7h14v14"/>',
    "hoist": (
        '<rect x="4.5" y="4.5" width="15" height="15" rx="2"/>'
        '<path d="M8.5 15.5l7-7"/><path d="M10 8.5h5.5V14"/>'
    ),
    # Full screen (task 9.26): four corners pointing out, or in to leave it.
    "full_screen": (
        '<path d="M4.5 9V4.5H9"/><path d="M15 4.5h4.5V9"/>'
        '<path d="M19.5 15v4.5H15"/><path d="M9 19.5H4.5V15"/>'
    ),
    "full_screen_exit": (
        '<path d="M9 4.5V9H4.5"/><path d="M19.5 9H15V4.5"/>'
        '<path d="M15 19.5V15h4.5"/><path d="M4.5 15H9v4.5"/>'
    ),
    "outline": (
        '<path d="M4.5 5.5h7"/><path d="M6.5 5.5v12"/><path d="M6.5 11.5h3M6.5 17.5h3"/>'
        '<path d="M12 11.5h7.5M12 17.5h7.5"/>'
    ),
    "history": (
        '<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M4.5 4.5V8H8"/>'
        '<path d="M12 8v4.2l2.8 1.8"/>'
    ),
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
    "autoscroll": (  # the anchor of middle-click autoscroll in the PDF pane (task 6.14)
        '<path d="m9 6.5 3-3 3 3M9 17.5l3 3 3-3M6.5 9l-3 3 3 3M17.5 9l3 3-3 3"/>'
        '<circle cx="12" cy="12" r="1.6" fill="C"/>'
    ),
    "chevron_down": '<path d="m6 9.5 6 6 6-6"/>',
    "chevron_up": '<path d="m6 14.5 6-6 6 6"/>',
    "chevron_left": '<path d="m14.5 6-6 6 6 6"/>',
    # The original PDF (task 5.8): the reader's three views and the pane's toolbar.
    "view_notes": (
        '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/>'
        '<path d="M7.5 9h9M7.5 12h9M7.5 15h5"/>'
    ),
    "view_split": (
        '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M12 4.5v15"/>'
        '<path d="M6.5 9h3M6.5 12h3M6.5 15h2"/><rect x="14.5" y="8" width="3" height="8" rx=".5"/>'
    ),
    "view_pdf": (
        '<path d="M6.5 3.5h7.5l4 4v13h-11.5z"/><path d="M14 3.5v4h4"/>'
        '<path d="M9.5 12h5M9.5 15.5h5"/>'
    ),
    "fit_width": (
        '<path d="M3.5 5v14M20.5 5v14"/><path d="M7 12h10"/>'
        '<path d="m9.5 9-3 3 3 3M14.5 9l3 3-3 3"/>'
    ),
    "fit_page": (
        '<rect x="5.5" y="3.5" width="13" height="17" rx="1.5"/>'
        '<path d="M9 10V8h2M15 10V8h-2M9 14v2h2M15 14v2h-2"/>'
    ),
    "zoom_in": (
        '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.4-4.4"/><path d="M8.5 11h5M11 8.5v5"/>'
    ),
    "zoom_out": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.4-4.4"/><path d="M8.5 11h5"/>',
    "scroll_pages": (
        '<rect x="6.5" y="2.5" width="11" height="8" rx="1"/>'
        '<rect x="6.5" y="13.5" width="11" height="8" rx="1"/><path d="M20.5 9v6"/>'
    ),
    # Two links of a chain: the note and the PDF scroll together (task 8.6).
    "link": (
        '<path d="M10.5 13.5a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1.4 1.4"/>'
        '<path d="M13.5 10.5a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.4-1.4"/>'
    ),
    "locate": (
        '<circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="1.6" fill="C"/>'
        '<path d="M12 3v3M12 18v3M3 12h3M18 12h3"/>'
    ),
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
    "note_previous": '<path d="m12.5 6-6 6 6 6"/><path d="m18.5 6-6 6 6 6"/>',
    "note_next": '<path d="m5.5 6 6 6-6 6"/><path d="m11.5 6 6 6-6 6"/>',
    "bold": (
        '<path d="M7.5 5h5.5a3.5 3.5 0 0 1 0 7H7.5z"/>'
        '<path d="M7.5 12h6.5a3.5 3.5 0 0 1 0 7H7.5z"/>'
    ),
    "italic": '<path d="M10.5 5h7M6.5 19h7M14 5l-4 14"/>',
    "code": '<path d="m8 7-5 5 5 5"/><path d="m16 7 5 5-5 5"/><path d="m13.5 5-3 14"/>',
    "formula": '<path d="M17.5 5.5h-11l6 6.5-6 6.5h11"/>',
    # A fraction: a line between two small boxes (task 7.24, typed equations).
    "equation": (
        '<path d="M5 12h14"/><rect x="9" y="4" width="6" height="5" rx="1"/>'
        '<rect x="9" y="15" width="6" height="5" rx="1"/>'
    ),
    # A triangle with an exclamation mark: LaTeX the app cannot draw (task 7.24).
    "warning": ('<path d="M12 4.5 3.5 19h17z"/><path d="M12 10v4.5"/><path d="M12 17v.01"/>'),
    # An x with a small 2 raised or lowered (task 7.20).
    "superscript": ('<path d="m4 9 8 9m0-9-8 9"/><path d="M15 5.5a2 2 0 1 1 3.4 1.4L15 10.5h4"/>'),
    "subscript": ('<path d="m4 6 8 9m0-9-8 9"/><path d="M15 13.5a2 2 0 1 1 3.4 1.4L15 18.5h4"/>'),
    # Callouts (task 8.13): a light bulb (Tip) and an exclamation mark in a circle
    # (Important).
    "bulb": (
        '<path d="M9 16.5c0-1.6-3-3-3-6.5a6 6 0 0 1 12 0c0 3.5-3 4.9-3 6.5z"/>'
        '<path d="M9.5 19h5M10.5 21.5h3"/>'
    ),
    "alert": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V13"/><path d="M12 16.3v.01"/>',
    # An omega, for the symbol picker (task 7.22).
    "symbol": '<path d="M4 19h5v-2a6 6 0 1 1 6 0v2h5"/>',
    "move_under": '<path d="M6 4v7.5a3 3 0 0 0 3 3h10"/><path d="m15 10.5 4 4-4 4"/>',
    # A highlighter pen, tip down-left, over the stroke it draws (task 6.16).
    "highlight": (
        '<path d="m14.5 4.5 5 5-7 7-3-.5-1.5-1.5-.5-3z"/><path d="m8 14.5-3 3 2 1 2.5-2"/>'
        '<path d="M4 21h16"/>'
    ),
    # Shown in study mode, and hidden (struck through): the eye toggle (task 6.17).
    "eye": (
        '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/>'
        '<circle cx="12" cy="12" r="3"/>'
    ),
    "eye_off": (
        '<path d="M9.9 5.8A9 9 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a16 16 0 0 1-2.4 3.2"/>'
        '<path d="M6.6 7.1C3.9 8.8 2.5 12 2.5 12S6 18.5 12 18.5a9 9 0 0 0 4.6-1.3"/>'
        '<path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/><path d="m3.5 3.5 17 17"/>'
    ),
    "palette": (
        '<path d="M12 4a8 8 0 1 0 0 16c1.2 0 1.8-.8 1.8-1.7 0-1.3-1-1.6-1-2.6'
        ' 0-.9.7-1.5 1.6-1.5H17a3 3 0 0 0 3-3C20 7.3 16.4 4 12 4z"/>'
        '<circle cx="8" cy="11" r="1"/><circle cx="10.5" cy="7.8" r="1"/>'
        '<circle cx="14.5" cy="8" r="1"/>'
    ),
    "monitor": (
        '<rect x="3.5" y="4.5" width="17" height="11.5" rx="2"/><path d="M12 16v3.5"/>'
        '<path d="M8 19.5h8"/>'
    ),
    "book": (
        '<path d="M5 5.5A1.5 1.5 0 0 1 6.5 4H19v13H6.5A1.5 1.5 0 0 0 5 18.5z"/>'
        '<path d="M5 18.5A1.5 1.5 0 0 0 6.5 20H19v-3"/>'
    ),
    "keyboard": (
        '<rect x="3" y="6" width="18" height="12" rx="2"/>'
        '<path d="M7 10h.01M10 10h.01M13 10h.01M16 10h.01M8 14h8"/>'
    ),
    "folder": (
        '<path d="M3.5 7a1.5 1.5 0 0 1 1.5-1.5h4.5l2 2h7.5A1.5 1.5 0 0 1 20.5 9v8.5'
        'A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>'
    ),
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5"/><path d="M12 7.6v.01"/>',
    "help": (
        '<circle cx="12" cy="12" r="8.5"/>'
        '<path d="M9.6 9.6a2.5 2.5 0 1 1 3.3 2.4c-.6.2-.9.7-.9 1.3v.6"/><path d="M12 16.6v.01"/>'
    ),
    "drop": (
        '<path d="M12 4v10.5"/><path d="m7.5 10 4.5 4.5 4.5-4.5"/>'
        '<path d="M4.5 15v3a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-3"/>'
    ),
    "font": '<path d="M5.5 19 12 5l6.5 14"/><path d="M8 14h8"/>',  # task 9.8
    "text_size": (
        '<path d="M4 7V5h10v2"/><path d="M9 5v14"/><path d="M14 12v-1.5h6V12"/>'
        '<path d="M17 10.5V19"/>'
    ),
    "width": (
        '<path d="M4 5v14M20 5v14"/><path d="M8 12h8"/>'
        '<path d="m10 9.5-2.5 2.5L10 14.5"/><path d="m14 9.5 2.5 2.5-2.5 2.5"/>'
    ),
    "spacing": (
        '<path d="M10 6h10M10 12h10M10 18h10"/><path d="m4 8 2-2 2 2"/>'
        '<path d="m4 16 2 2 2-2"/><path d="M6 6v12"/>'
    ),
    "tag": (
        '<path d="M4 12.5V5a1 1 0 0 1 1-1h7.5l7.5 7.5-8.5 8.5z"/>'
        '<circle cx="8.5" cy="8.5" r="1.3"/>'
    ),
    "bookmark": '<path d="M7 4h10v16l-5-4-5 4z"/>',
    "bookmark_filled": '<path d="M7 4h10v16l-5-4-5 4z" fill="C"/>',  # a bookmarked card
    "sparkle": '<path d="M12 3.5 13.8 10 20.5 12 13.8 14 12 20.5 10.2 14 3.5 12 10.2 10z"/>',
    "save": (
        '<path d="M5 4.5h11l3.5 3.5V19a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5.5a1 1 0 0 1 1-1z"/>'
        '<path d="M8 4.5v4.5h7V4.5"/><rect x="7.5" y="13" width="9" height="7"/>'
    ),
    "grip": (
        '<circle cx="9" cy="6.5" r="1" fill="C"/><circle cx="15" cy="6.5" r="1" fill="C"/>'
        '<circle cx="9" cy="12" r="1" fill="C"/><circle cx="15" cy="12" r="1" fill="C"/>'
        '<circle cx="9" cy="17.5" r="1" fill="C"/><circle cx="15" cy="17.5" r="1" fill="C"/>'
    ),
    "select": (
        '<rect x="4" y="4" width="16" height="6" rx="1.5"/><path d="M8 14h12M8 18h12M4 14v4"/>'
    ),
    "escape": '<path d="M9 7 4 12l5 5"/><path d="M4 12h10a5 5 0 0 1 5 5"/>',
    "droplet": '<path d="M12 3.5s6 6.5 6 10.5a6 6 0 0 1-12 0c0-4 6-10.5 6-10.5z"/>',
    # A wide, flat house-painting brush (task 7.7): handle, metal band, square bristles.
    "brush": (
        '<rect x="10.25" y="2.5" width="3.5" height="6.5" rx="1.75"/>'
        '<rect x="6" y="9" width="12" height="3.5" rx="0.8"/>'
        '<path d="M6.5 12.5V19a1.5 1.5 0 0 0 1.5 1.5h8a1.5 1.5 0 0 0 1.5-1.5v-6.5"/>'
        '<path d="M10 15.5v5M14 15.5v5"/>'
    ),
    "header": '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 8.5h16M4 15.5h16"/>',
    "hash": '<path d="M9.5 4 8 20M16 4l-1.5 16M4.5 9h15M4 15h15"/>',
    "list": (
        '<path d="M9 6.5h11M9 12h11M9 17.5h11"/><path d="M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01"/>'
    ),
    "notebook": (
        '<rect x="5" y="3.5" width="14" height="17" rx="2"/><path d="M9 3.5v17"/>'
        '<path d="M12 8h4M12 11.5h4"/>'
    ),
    # Notemate (task 8.20): a face, a resize arrow, a pointer and a corner of a screen.
    "smile": (
        '<circle cx="12" cy="12" r="8.5"/><path d="M8.5 14q3.5 3 7 0"/>'
        '<circle cx="9.5" cy="10" r="0.9" fill="C"/><circle cx="14.5" cy="10" r="0.9" fill="C"/>'
    ),
    "resize": '<path d="M5 19 19 5"/><path d="M12.5 5H19v6.5"/><path d="M5 12.5V19h6.5"/>',
    "pointer": '<path d="M6 3.5v15l4-3.8 2.8 6 2.7-1.3-2.8-5.8H18z"/>',
    "corner": (
        '<rect x="3.5" y="5" width="17" height="14" rx="2"/>'
        '<rect x="13" y="13" width="5" height="3.5" rx="0.8" fill="C"/>'
    ),
    "reset": '<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M4.5 4.5v4h4"/>',
    # Notemate reactions (task 8.22): a lightning bolt and a crescent moon.
    "bolt": '<path d="M13.5 3 6 13.5h5.5L10 21l8-11h-5.5z"/>',
    "moon": '<path d="M15 4.5a8 8 0 1 0 4.5 11.5A7 7 0 0 1 15 4.5z"/>',
    "archive": (
        '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1"/>'
        '<path d="M5 9v9.5a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9"/><path d="M10 13h4"/>'
    ),
    "restore": (
        '<path d="M4.5 12a7.5 7.5 0 1 0 2.2-5.3"/><path d="M4.5 4.5v4h4"/>'
        '<path d="M12 8v4l2.5 2.5"/>'
    ),
    # The Workshop (task 8.7): a hammer, a stack of cards, linked ideas, a curve on axes.
    "workshop": (
        '<path transform="rotate(45 12 12)"'
        ' d="M6.5 4h8.5c2.6 0 4.4 1.3 5 4-1.7-1.2-3-1.5-5-1.5v3H6.5z"/>'
        '<path transform="rotate(45 12 12)" d="M9.3 9.5V20a1.7 1.7 0 0 0 3.4 0V9.5"/>'
    ),
    "cards": (
        '<rect x="4" y="8" width="13" height="11" rx="2"/>'
        '<path d="M8 5h10a2 2 0 0 1 2 2v8"/><path d="M7.5 12h6M7.5 15h4"/>'
    ),
    # Joining two cards of a board, and a line's arrowheads (task 8.11).
    "connect": (
        '<circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="5.5" r="2.5"/>'
        '<path d="M7.5 16.5 16.5 7.5"/>'
    ),
    "line_plain": '<path d="M4 12h16"/>',
    "line_to": '<path d="M4 12h15.5M14.5 7l5 5-5 5"/>',
    "line_from": '<path d="M20 12H4.5M9.5 7l-5 5 5 5"/>',
    "line_both": '<path d="M4 12h16M8.5 7.5 4 12l4.5 4.5M15.5 7.5 20 12l-4.5 4.5"/>',
    "concept_map": (
        '<rect x="3.5" y="9.5" width="6" height="5" rx="1.5"/>'
        '<rect x="15" y="4" width="5.5" height="5" rx="1.5"/>'
        '<rect x="15" y="15" width="5.5" height="5" rx="1.5"/>'
        '<path d="M9.5 11 15 7M9.5 13l5.5 4"/>'
    ),
    "minus": '<path d="M5 12h14"/>',
    "graph": '<path d="M4.5 4v15.5H20"/><path d="M7 16c2.5 0 3-9 6-9s3 5.5 6.5 5.5"/>',
    "chart": '<path d="M4.5 4v15.5H20"/><path d="M8.8 16v-4M13 16V7.5M17.2 16v-6"/>',
    "chart_line": '<path d="M4.5 4v15.5H20"/><path d="m7.5 14.5 3.5-4 3.5 2.5 4.5-6"/>',
    "chart_pie": (
        '<path d="M11 5a7.5 7.5 0 1 0 8 8h-8z"/><path d="M14.5 3.8a7 7 0 0 1 5.7 5.7h-5.7z"/>'
    ),
    # Geometry diagrams (task 9.25): the diagram itself, its tools, and what a side can have.
    "diagram": '<path d="M4.5 5v14.5H19z"/><path d="M4.5 15.5h4v4"/>',
    "tool_select": (
        '<path d="M5 8V5h3M11 5h2M16 5h3v3M19 11v2M19 16v3h-3M13 19h-2M8 19H5v-3M5 13v-2"/>'
    ),
    "tool_point": '<circle cx="12" cy="12" r="3.2" fill="C"/>',
    "tool_line": (
        '<path d="M6 18 18 6"/><circle cx="5.5" cy="18.5" r="1.6" fill="C"/>'
        '<circle cx="18.5" cy="5.5" r="1.6" fill="C"/>'
    ),
    "tool_polygon": '<path d="M5 18.5 12 5l7.5 13.5z"/>',
    "tool_circle": '<circle cx="12" cy="12" r="7.5"/><circle cx="12" cy="12" r="1" fill="C"/>',
    "tool_arc": (
        '<path d="M4.5 16.5A9 9 0 0 1 19 13"/><circle cx="4.5" cy="16.5" r="1.4" fill="C"/>'
        '<circle cx="19" cy="13" r="1.4" fill="C"/>'
    ),
    "tool_angle": '<path d="M19.5 18.5h-15L15.5 5"/><path d="M12.5 18.5a8 8 0 0 0-2.9-6.2"/>',
    "tool_text": '<path d="M5.5 6.5V5h13v1.5M12 5v14M9.5 19h5"/>',
    # What a diagram makes from its points (task 10.5), and a point that was made.
    "tool_construct": (
        '<circle cx="12" cy="5.5" r="2"/><path d="M11 7.3 6 19.5M13 7.3l5 12.2"/>'
        '<path d="M7.2 15.5q4.8 2.6 9.6 0"/>'
    ),
    "made_midpoint": (
        '<path d="M4 17 20 7"/><circle cx="4" cy="17" r="1.5" fill="C"/>'
        '<circle cx="20" cy="7" r="1.5" fill="C"/>'
        '<path d="m12 8.6 3.4 3.4-3.4 3.4L8.6 12z" fill="C"/>'
    ),
    "made_foot": (
        '<path d="M3.5 18.5h17M12 6v12.5"/><circle cx="12" cy="5" r="1.6" fill="C"/>'
        '<path d="M12 14.5h4v4"/>'
    ),
    "made_parallel": (
        '<path d="M3.5 18.5 16 11.5M8 11.5l12.5-7"/><circle cx="14.2" cy="8" r="1.7" fill="C"/>'
    ),
    "made_bisector": (
        '<path d="M4 14h16"/><circle cx="4" cy="14" r="1.5" fill="C"/>'
        '<circle cx="20" cy="14" r="1.5" fill="C"/><path d="M12 4v16"/>'
        '<path d="M12 10.5h3.5V14"/>'
    ),
    "made_angle": ('<path d="M20 19H4L13 4.5"/><path d="M4 19 19.5 10" stroke-dasharray="3 3"/>'),
    "made_tangent": (
        '<circle cx="9" cy="14.5" r="5.5"/><path d="M3.5 7.6 20 4.5M20 4.5l-7.6 14.8"/>'
        '<circle cx="20" cy="4.5" r="1.5" fill="C"/>'
    ),
    "made_meet": (
        '<path d="M4.5 6 19.5 18M4.5 18 19.5 6"/><circle cx="12" cy="12" r="2.4" fill="C"/>'
    ),
    "point_made": '<path d="M12 7.2 16.8 12 12 16.8 7.2 12z" fill="C"/>',
    "snap": '<path d="M4 9h16M4 15h16M9 4v16M15 4v16"/>',
    "arrow_none": '<path d="M5 12h14"/>',
    "arrow_end": '<path d="M4.5 12h15M14 6.5l5.5 5.5-5.5 5.5"/>',
    "arrow_start": '<path d="M19.5 12h-15M10 6.5 4.5 12l5.5 5.5"/>',
    "arrow_both": '<path d="M3.5 12h17M8 7.5 3.5 12 8 16.5M16 7.5l4.5 4.5-4.5 4.5"/>',
    "line_dashed": '<path d="M3.5 12h4.5M10 12h4M16 12h4.5"/>',
    "line_dotted": '<path d="M4 12h.01M9.3 12h.01M14.7 12h.01M20 12h.01"/>',
    "mark_one": '<path d="M2.5 12h19M12 6v12"/>',
    "mark_two": '<path d="M2.5 12h19M9.5 6v12M14.5 6v12"/>',
    "mark_three": '<path d="M2.5 12h19M7.5 6v12M12 6v12M16.5 6v12"/>',
    "mark_parallel": '<path d="M2.5 12h19M9.5 7l5 5-5 5"/>',
    "mark_parallel_two": '<path d="M2.5 12h19M6.5 7l5 5-5 5M12.5 7l5 5-5 5"/>',
    "arcs_one": '<path d="M20 18.5H4L14.5 5"/><path d="M12 18.5a8 8 0 0 0-3.1-6.3"/>',
    "arcs_two": (
        '<path d="M20 18.5H4L14.5 5"/>'
        '<path d="M10.5 18.5a6.5 6.5 0 0 0-2.5-5.1M14.5 18.5A10.5 10.5 0 0 0 10.4 10.2"/>'
    ),
    "arcs_three": (
        '<path d="M20 18.5H4L14.5 5"/><path d="M9.5 18.5a5.5 5.5 0 0 0-2.1-4.3'
        'M13 18.5a9 9 0 0 0-3.5-7.1M16.5 18.5A12.5 12.5 0 0 0 11.7 8.6"/>'
    ),
    "arcs_right": '<path d="M5.5 4.5v14h14"/><path d="M5.5 11.5h7v7"/>',
    "clock": '<circle cx="12" cy="12" r="8"/><path d="M12 7.5V12l3 2"/>',
    "open_external": (
        '<path d="M14 4.5h5.5V10"/><path d="M19.5 4.5 11 13"/>'
        '<path d="M18 14v4.5a1 1 0 0 1-1 1H5.5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1H10"/>'
    ),
}

NAMES: Final = frozenset(_SHAPES)
# What each icon made by ``icon()`` shows, by ``QIcon.cacheKey()``: (name, colour), so a
# hover animation (task 7.8, ``ui/icon_motion.py``) can tell which icon a button shows.
_SPECS: dict[int, tuple[str, str]] = {}


def body(name: str) -> str:
    """The SVG elements of icon ``name`` (before colouring)."""
    return _SHAPES[name]


def svg(name: str, colour: str, stroke: float = 1.8, shapes: str | None = None) -> str:
    """The SVG text of icon ``name`` drawn in ``colour`` (``shapes``: other elements in
    place of the icon's own, such as a frame of its animation)."""
    body = (shapes if shapes is not None else _SHAPES[name]).replace('fill="C"', f'fill="{colour}"')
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
    _SPECS[result.cacheKey()] = (name, colour)
    return result


def spec_of(shown: QIcon) -> tuple[str, str] | None:
    """(name, colour) of an icon made by ``icon()``; None for any other."""
    return _SPECS.get(shown.cacheKey())


def logo(size: int, ratio: float = 2.0) -> QPixmap:
    """The app logo (``assets/logo.svg``, from ``docs/design/Logo.svg``): a stack of books on
    a cream tile. It keeps its own colours in every theme."""
    text = files("notes_helper.ui").joinpath("assets", "logo.svg").read_text(encoding="utf-8")
    return render(text, size, ratio)
