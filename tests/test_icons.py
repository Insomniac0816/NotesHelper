"""Line icons and the app logo (ui/icons.py)."""

from PySide6.QtWidgets import QApplication

from notes_helper.ui.icons import NAMES, icon, logo


def test_logo_draws_only_its_tile(qapp: QApplication) -> None:
    image = logo(60).toImage()
    assert image.width() == 120  # drawn at 2x for sharp high-DPI screens
    assert image.pixelColor(0, 0).alpha() == 0  # rounded corner: no frame background
    centre = image.pixelColor(10, 60)  # the cream tile, left of the books
    assert centre.alpha() == 255 and centre.lightness() > 200


def test_every_icon_renders(qapp: QApplication) -> None:
    for name in NAMES:
        assert not icon(name, "#123456").isNull()
