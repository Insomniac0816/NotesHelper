"""Pictures cropped to fill, and when animations play (ui/animation.py)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, QSizeF
from PySide6.QtGui import QColor, QImage, QMovie, QPainter
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from animated_images import animated_gif, animated_webp
from notes_helper.ui import animation
from notes_helper.ui.animation import (
    CoverArt,
    PlaybackGate,
    animations_enabled,
    fill_source,
    set_animations_enabled,
)

WAIT_MS = 5_000


@pytest.fixture(autouse=True)
def in_front(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Tests run while other apps may be in front: count this one as active."""
    monkeypatch.setattr(animation, "app_in_front", lambda: True)
    yield
    set_animations_enabled(True)


def test_fill_source_crops_the_centre() -> None:
    wide = fill_source(QSizeF(400, 100), QSizeF(100, 100))
    assert (wide.x(), wide.y(), wide.width(), wide.height()) == (150, 0, 100, 100)
    tall = fill_source(QSizeF(100, 400), QSizeF(200, 100))
    assert (tall.x(), tall.y(), tall.width(), tall.height()) == (0, 175, 100, 50)
    assert fill_source(QSizeF(0, 0), QSizeF(10, 10)).isEmpty()


def test_fill_source_moves_to_the_focus_and_stops_at_edges() -> None:
    picture, area = QSizeF(100, 400), QSizeF(100, 100)
    top = fill_source(picture, area, (0.5, 0.0))
    assert (top.y(), top.height()) == (0, 100)
    near_top = fill_source(picture, area, (0.5, 0.25))
    assert near_top.y() == 50  # the focus row (100) sits in the middle of the crop
    bottom = fill_source(picture, area, (0.5, 1.0))
    assert bottom.y() == 300
    sideways = fill_source(picture, area, (0.0, 0.5))
    assert sideways.x() == 0 and sideways.width() == 100  # no overflow across: no effect


def test_still_picture_shows_the_part_around_the_focus(qapp: QApplication, tmp_path: Path) -> None:
    source = QImage(40, 160, QImage.Format.Format_RGB32)
    source.fill(QColor("#0000ff"))
    painter = QPainter(source)
    painter.fillRect(0, 0, 40, 40, QColor("#ff0000"))
    painter.end()
    path = tmp_path / "tall.png"
    assert source.save(str(path))
    art = CoverArt(path, animated=False)
    image = QImage(40, 40, QImage.Format.Format_RGB32)
    for focus, colour in (((0.5, 0.0), "#ff0000"), ((0.5, 0.5), "#0000ff")):
        image.fill(QColor("#000000"))
        painter = QPainter(image)
        assert art.paint(painter, QRectF(0, 0, 40, 40), focus)
        painter.end()
        assert image.pixelColor(20, 20).name() == colour


def _render(art: CoverArt, width: int, height: int) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#000000"))
    painter = QPainter(image)
    assert art.paint(painter, QRectF(0, 0, width, height))
    painter.end()
    return image


def test_still_picture_fills_without_stretching(qapp: QApplication, tmp_path: Path) -> None:
    # Left half red, right half blue; drawn into a tall area, the middle of it shows.
    source = QImage(200, 50, QImage.Format.Format_RGB32)
    source.fill(QColor("#ff0000"))
    painter = QPainter(source)
    painter.fillRect(100, 0, 100, 50, QColor("#0000ff"))
    painter.end()
    path = tmp_path / "split.png"
    assert source.save(str(path))
    image = _render(CoverArt(path, animated=False), 40, 80)
    assert image.pixelColor(2, 40).name() == "#ff0000"  # no black bars: it fills
    assert image.pixelColor(37, 40).name() == "#0000ff"
    assert image.pixelColor(20, 2).name() != "#000000"


def test_animated_picture_paints_its_first_frame(qapp: QApplication, tmp_path: Path) -> None:
    path = tmp_path / "a.gif"
    path.write_bytes(animated_gif(30, 10, ["#ff0000", "#00ff00"]))
    art = CoverArt(path, animated=True)
    image = _render(art, 20, 20)
    assert image.pixelColor(10, 10).name() == "#ff0000"
    assert image.pixelColor(1, 1).name() == "#ff0000"


@pytest.fixture(params=["gif", "webp"])
def shown(
    request: pytest.FixtureRequest, qtbot: QtBot, tmp_path: Path
) -> tuple[QWidget, CoverArt, PlaybackGate]:
    colours = ["#ff0000", "#00ff00", "#0000ff"]
    path = tmp_path / f"a.{request.param}"
    if request.param == "gif":
        path.write_bytes(animated_gif(20, 20, colours, delay_cs=2))
    else:
        path.write_bytes(animated_webp(20, 20, colours, duration_ms=20))
    widget = QWidget()
    widget.resize(100, 100)
    qtbot.addWidget(widget)
    art = CoverArt(path, animated=True, parent=widget)
    gate = PlaybackGate(widget, art)
    widget.show()
    qtbot.waitExposed(widget)
    gate.refresh()
    return widget, art, gate


def test_animation_plays_while_shown(
    qtbot: QtBot, shown: tuple[QWidget, CoverArt, PlaybackGate]
) -> None:
    _widget, art, _gate = shown
    assert art.is_playing()
    with qtbot.waitSignal(art.changed, timeout=WAIT_MS):
        pass


def test_animation_pauses_while_minimised(
    qtbot: QtBot, shown: tuple[QWidget, CoverArt, PlaybackGate]
) -> None:
    widget, art, _gate = shown
    widget.showMinimized()
    qtbot.waitUntil(lambda: not art.is_playing(), timeout=WAIT_MS)
    assert art.movie is not None and art.movie.state() == QMovie.MovieState.Paused
    widget.showNormal()
    qtbot.waitUntil(art.is_playing, timeout=WAIT_MS)


def test_animation_pauses_when_hidden_or_in_background(
    qtbot: QtBot,
    shown: tuple[QWidget, CoverArt, PlaybackGate],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    widget, art, gate = shown
    widget.hide()
    assert not art.is_playing()
    widget.show()
    qtbot.waitUntil(art.is_playing, timeout=WAIT_MS)
    monkeypatch.setattr(animation, "app_in_front", lambda: False)
    gate.refresh()  # the app's state change calls this
    assert not art.is_playing()


def test_switch_off_shows_the_first_frame(
    qtbot: QtBot, shown: tuple[QWidget, CoverArt, PlaybackGate]
) -> None:
    _widget, art, _gate = shown
    movie = art.movie
    assert movie is not None
    qtbot.waitUntil(lambda: movie.currentFrameNumber() > 0, timeout=WAIT_MS)
    set_animations_enabled(False)
    assert not animations_enabled()
    assert movie.state() == QMovie.MovieState.NotRunning
    assert movie.currentFrameNumber() == 0
    set_animations_enabled(True)
    qtbot.waitUntil(art.is_playing, timeout=WAIT_MS)


def test_still_pictures_never_play(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "p.png"
    image = QImage(10, 10, QImage.Format.Format_RGB32)
    image.fill(QColor("#123456"))
    assert image.save(str(path))
    widget = QWidget()
    qtbot.addWidget(widget)
    art = CoverArt(path, animated=False, parent=widget)
    gate = PlaybackGate(widget, art)
    widget.show()
    gate.refresh()
    assert art.movie is None and not gate.should_play()
