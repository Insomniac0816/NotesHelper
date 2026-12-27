"""When the app takes a screen reader to be running (task 9.10)."""

from __future__ import annotations

import sys

import pytest

from notes_helper.ui import screen_reader


@pytest.mark.parametrize(
    ("active", "flag", "narrator", "platform", "expected"),
    [
        (False, True, True, "win32", False),  # it has not found the app
        (True, False, False, "win32", False),  # an input method or the like
        (True, True, False, "win32", True),  # NVDA, JAWS
        (True, False, True, "win32", True),  # Narrator
        (True, False, False, "darwin", True),
        (False, False, False, "darwin", False),
    ],
)
def test_listening(
    monkeypatch: pytest.MonkeyPatch,
    active: bool,
    flag: bool,
    narrator: bool,
    platform: str,
    expected: bool,
) -> None:
    class Accessible:
        @staticmethod
        def isActive() -> bool:  # noqa: N802 (Qt's name)
            return active

    monkeypatch.setattr(screen_reader, "QAccessible", Accessible)
    monkeypatch.setattr(screen_reader, "flag_set", lambda: flag)
    monkeypatch.setattr(screen_reader, "narrator_on", lambda: narrator)
    monkeypatch.setattr(sys, "platform", platform)
    assert screen_reader.listening() is expected


def test_the_signs_can_be_read_here() -> None:
    assert screen_reader.flag_set() in (True, False)
    assert screen_reader.narrator_on() in (True, False)
