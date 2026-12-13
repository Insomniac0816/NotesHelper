from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.theme import DARK


def test_main_window_opens_with_title(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    assert window.windowTitle() == "Notes Helper"
    assert window.isVisible()


def test_dark_theme_paints_window_background(qtbot: QtBot, qapp: QApplication) -> None:
    apply_theme(qapp, DARK)
    try:
        window = MainWindow()
        qtbot.addWidget(window)
        window.show()
        qtbot.waitExposed(window)

        # Render the window and sample a pixel: checks what is actually painted.
        image = window.grab().toImage()
        colour = image.pixelColor(image.width() // 2, image.height() // 2).name()
        assert colour == DARK.window_bg
    finally:
        qapp.setStyleSheet("")
