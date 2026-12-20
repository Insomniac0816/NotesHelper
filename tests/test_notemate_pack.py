"""Task 8.22: reading a notemate pack (``core.notemate_pack``): each state's folder, the
main picture by its name or the first in natural order, a zipped outer folder, and the
entries skipped and named (unknown, a video, an unsafe path, too big), with every limit
against a zip bomb."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from notes_helper.core.notemate_idle import State
from notes_helper.core.notemate_pack import (
    EMPTY_MESSAGE,
    MAX_ENTRIES,
    MAX_ENTRY_BYTES,
    MAX_PACK_BYTES,
    NOT_A_PACK_MESSAGE,
    TOO_BIG_REASON,
    TOO_LARGE_MESSAGE,
    TOO_MANY_MESSAGE,
    UNKNOWN_REASON,
    VIDEO_REASON,
    Entry,
    NotematePack,
    PackError,
    Skipped,
    plan_pack,
    safe_parts,
)


def _plan(*names: str) -> dict[State, list[str]]:
    plan = plan_pack((name, 10, name.endswith("/")) for name in names)
    return {state: [entry.name for entry in entries] for state, entries in plan.sets.items()}


def _zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return path


def test_each_state_has_its_folder_and_the_top_is_idle() -> None:
    sets = _plan(
        "yawn.gif",
        "Typing/",
        "Typing/tap.gif",
        "happy/jump.webp",
        "SLEEPING/zzz.png",
        "idle/look.jpg",
    )
    assert sets == {
        State.IDLE: ["idle/look.jpg", "yawn.gif"],
        State.TYPING: ["Typing/tap.gif"],
        State.HAPPY: ["happy/jump.webp"],
        State.SLEEPING: ["SLEEPING/zzz.png"],
    }


def test_main_is_the_file_called_main_else_the_first_in_natural_order() -> None:
    sets = _plan(
        "typing/tap10.gif", "typing/tap2.gif", "typing/Main.webp", "happy/b.gif", "happy/a10.gif"
    )
    assert sets[State.TYPING] == ["typing/Main.webp", "typing/tap2.gif", "typing/tap10.gif"]
    assert sets[State.HAPPY] == ["happy/a10.gif", "happy/b.gif"]


def test_a_zipped_folder_is_read_without_its_outer_folder() -> None:
    sets = _plan("cats/", "cats/main.gif", "cats/typing/tap.gif")
    assert sets == {State.IDLE: ["cats/main.gif"], State.TYPING: ["cats/typing/tap.gif"]}


def test_unknown_folders_files_and_videos_are_skipped_and_named() -> None:
    plan = plan_pack(
        [
            ("readme.txt", 5, False),
            ("dancing/jig.gif", 5, False),
            ("typing/deep/tap.gif", 5, False),
            ("happy/clip.mp4", 5, False),
            ("happy/ok.gif", 5, False),
        ]
    )
    assert plan.skipped == [
        Skipped("readme.txt", UNKNOWN_REASON),
        Skipped("dancing/jig.gif", UNKNOWN_REASON),
        Skipped("typing/deep/tap.gif", UNKNOWN_REASON),
        Skipped("happy/clip.mp4", VIDEO_REASON),
    ]
    assert plan.sets == {State.HAPPY: [Entry("happy/ok.gif", 5)]}
    assert plan.skipped[3].text() == "\"happy/clip.mp4\" can't be shown. Videos aren't supported."


def test_unsafe_paths_are_skipped_and_named() -> None:
    for name in ("../x.gif", "/etc/x.gif", "C:/x.gif", "typing/../../x.gif", "a\\..\\x.gif"):
        assert safe_parts(name) is None, name
        assert plan_pack([(name, 5, False)]).skipped == [Skipped(name, UNKNOWN_REASON)]
    assert safe_parts("typing\\tap.gif") == ("typing", "tap.gif")


def test_clutter_from_the_computer_is_left_out_quietly() -> None:
    plan = plan_pack(
        [
            ("__MACOSX/._main.gif", 5, False),
            (".DS_Store", 5, False),
            ("typing/Thumbs.db", 5, False),
            ("main.gif", 5, False),
        ]
    )
    assert plan.skipped == []
    assert [e.name for e in plan.sets[State.IDLE]] == ["main.gif"]


def test_an_entry_bigger_than_the_limit_is_skipped_by_its_size() -> None:
    plan = plan_pack([("happy/huge.gif", MAX_ENTRY_BYTES + 1, False)])
    assert plan.skipped == [Skipped("happy/huge.gif", TOO_BIG_REASON)]
    assert TOO_BIG_REASON == "is larger than 30 MB."


def test_an_oversized_entry_in_a_real_zip_is_skipped_unread(tmp_path: Path) -> None:
    pack = _zip(
        tmp_path / "bomb.zip",
        {"main.gif": b"GIF89a small", "sleeping/huge.gif": bytes(MAX_ENTRY_BYTES + 1)},
    )
    assert pack.stat().st_size < 1024 * 1024  # it compresses: a zip bomb in miniature
    with NotematePack(pack) as opened:
        assert opened.plan.skipped == [Skipped("sleeping/huge.gif", TOO_BIG_REASON)]
        (main,) = opened.plan.sets[State.IDLE]
        assert opened.read(main) == b"GIF89a small"


def test_reading_never_goes_past_the_limit(tmp_path: Path) -> None:
    pack = _zip(tmp_path / "liar.zip", {"main.gif": bytes(MAX_ENTRY_BYTES + 1)})
    with NotematePack.__new__(NotematePack) as opened:  # skip the plan's own size check
        opened._zip = zipfile.ZipFile(pack)
        assert opened.read(Entry("main.gif", 10)) is None


def test_too_many_entries_and_no_zip_and_no_pictures_are_refused(tmp_path: Path) -> None:
    many = _zip(tmp_path / "many.zip", {f"p{n}.gif": b"x" for n in range(MAX_ENTRIES + 1)})
    with pytest.raises(PackError, match="more than 128 files"):
        NotematePack(many)
    assert str(PackError(TOO_MANY_MESSAGE))
    fake = tmp_path / "fake.zip"
    fake.write_bytes(b"not a zip at all")
    with pytest.raises(PackError) as error:
        NotematePack(fake)
    assert str(error.value) == NOT_A_PACK_MESSAGE
    empty = _zip(tmp_path / "empty.zip", {"readme.txt": b"hello"})
    with pytest.raises(PackError) as error:
        NotematePack(empty)
    assert str(error.value) == EMPTY_MESSAGE


def test_nothing_is_written_from_the_archive(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    pack = _zip(tmp_path / "evil.zip", {"../escaped.gif": b"GIF89a", "main.gif": b"GIF89a"})
    with NotematePack(pack) as opened:
        assert opened.plan.skipped == [Skipped("../escaped.gif", UNKNOWN_REASON)]
        for entries in opened.plan.sets.values():
            for entry in entries:
                opened.read(entry)
    assert not (tmp_path / "escaped.gif").exists()
    assert list(folder.iterdir()) == []


def test_a_pack_may_unpack_to_512_mb() -> None:
    assert MAX_PACK_BYTES == 512 * 1024 * 1024
    assert TOO_LARGE_MESSAGE == "It unpacks to more than 512 MB, so it isn't read."
