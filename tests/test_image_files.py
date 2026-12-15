"""Writing an import's pictures in the background (importer/image_files.py)."""

from __future__ import annotations

import functools
import threading
from pathlib import Path

import pytest

from notes_helper.importer.image_files import ImageWriter


def test_finish_waits_for_every_file(tmp_path: Path) -> None:
    writer = ImageWriter(workers=2)
    paths = [tmp_path / f"{i}.png" for i in range(10)]
    for i, path in enumerate(paths):
        writer.submit(path, functools.partial(bytes, [i] * 100))
    writer.finish()
    assert [p.read_bytes() for p in paths] == [bytes([i]) * 100 for i in range(10)]
    assert writer.paths == paths


def test_a_path_asked_for_is_known_before_it_is_written(tmp_path: Path) -> None:
    gate = threading.Event()
    writer = ImageWriter(workers=1)
    path = tmp_path / "a.png"

    def slow() -> bytes:
        gate.wait(5)
        return b"png"

    writer.submit(path, slow)
    assert path in writer and not path.exists()  # so a repeated picture is not asked again
    assert tmp_path / "b.png" not in writer
    gate.set()
    writer.finish()
    assert path.read_bytes() == b"png"


def test_finish_raises_the_first_error(tmp_path: Path) -> None:
    gate = threading.Event()

    def broken() -> bytes:
        gate.wait(5)  # fails only once "b" is asked for, so finish() is what raises
        raise OSError("disk full")

    writer = ImageWriter(workers=1)
    writer.submit(tmp_path / "a.png", broken)
    writer.submit(tmp_path / "b.png", lambda: b"ok")
    gate.set()
    with pytest.raises(OSError, match="disk full"):
        writer.finish()


def test_submit_raises_once_a_file_failed(tmp_path: Path) -> None:
    def broken() -> bytes:
        raise OSError("disk full")

    writer = ImageWriter(workers=1, max_pending=1)
    writer.submit(tmp_path / "a.png", broken)
    with pytest.raises(OSError, match="disk full"):
        # "b" waits for "a" to end, so "c" at the latest sees the failure.
        writer.submit(tmp_path / "b.png", lambda: b"b")
        writer.submit(tmp_path / "c.png", lambda: b"c")
    writer.abort()


def test_abort_drops_waiting_files_and_none_appears_after_it(tmp_path: Path) -> None:
    started, gate = threading.Event(), threading.Event()

    def first() -> bytes:
        started.set()
        gate.wait(5)
        return b"first"

    writer = ImageWriter(workers=1, max_pending=3)
    writer.submit(tmp_path / "a.png", first)
    writer.submit(tmp_path / "b.png", lambda: b"second")
    started.wait(5)
    threading.Timer(0.05, gate.set).start()
    writer.abort()  # waits for "a" being written; "b" is never started
    assert (tmp_path / "a.png").exists() and not (tmp_path / "b.png").exists()
    assert writer.paths == [tmp_path / "a.png", tmp_path / "b.png"]  # both, for cleanup


def test_submit_waits_while_too_many_files_are_pending(tmp_path: Path) -> None:
    gate = threading.Event()
    writer = ImageWriter(workers=1, max_pending=1)

    def first() -> bytes:
        gate.wait(5)
        return b"a"

    writer.submit(tmp_path / "a.png", first)
    done = threading.Event()

    def second() -> None:
        writer.submit(tmp_path / "b.png", lambda: b"b")
        done.set()

    thread = threading.Thread(target=second)
    thread.start()
    assert not done.wait(0.2)  # blocked: one picture's pixels in memory at a time
    gate.set()
    assert done.wait(5)
    thread.join()
    writer.finish()
    assert (tmp_path / "b.png").read_bytes() == b"b"
