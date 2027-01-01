"""The settings store (ui/settings/store.py), the leftover cleanup at startup
(db/files.py) and the import's cleanup toggles (importer/pipeline.py)."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from import_helpers import LECTURE_REMOVED, lecture_pdf
from notes_helper.core.theme_styles import AccentName, StyleName
from notes_helper.db import Repository, connect
from notes_helper.db.backup import Schedule
from notes_helper.db.cleanup import Leftovers
from notes_helper.db.files import NOTES_DIR, STAGING_DIR, delete_note, note_dir
from notes_helper.importer import pipeline
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import (
    ALL_SETTINGS,
    AppSettings,
    ExportFolder,
    Place,
    Theme,
)


def _ini(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


def test_defaults_match_the_mockup() -> None:
    prefs = AppSettings()
    assert prefs.get(store.THEME) is Theme.DARK
    assert prefs.get(store.TEXT_SIZE) == 16
    assert prefs.get(store.SIDEBAR_START) is store.SidebarStart.EXPANDED
    assert prefs.get(store.DRAG_HANDLES)
    assert prefs.get(store.CONFIRM_DELETE) and prefs.get(store.SELECT_BLOCKS)
    assert not prefs.get(store.ESCAPE_LEAVES_ROWS)
    assert prefs.get(store.ANIMATIONS)
    for place in Place:
        wallpaper = prefs.wallpaper(place)
        assert wallpaper.file is None and (wallpaper.opacity, wallpaper.dim) == (60, 20)
    assert prefs.removed_kept() == frozenset()


def test_settings_persist_between_runs(tmp_path: Path) -> None:
    prefs = AppSettings(_ini(tmp_path))
    prefs.set(store.THEME, Theme.LIGHT)
    prefs.set(store.TEXT_SIZE, 20)
    prefs.set(store.DRAG_HANDLES, False)
    prefs.set(store.READER_WIDTH, store.ReaderWidth.NARROW)
    prefs.set(store.WALLPAPER[Place.HOME].opacity, 35)
    prefs.set_wallpaper_file(Place.NOTEBOOK, "abc.jpg", (0.2, 0.9))
    prefs.sync()
    del prefs

    again = AppSettings(_ini(tmp_path))
    assert again.get(store.THEME) is Theme.LIGHT
    assert again.get(store.TEXT_SIZE) == 20
    assert again.get(store.DRAG_HANDLES) is False
    assert again.get(store.READER_WIDTH) is store.ReaderWidth.NARROW
    assert again.wallpaper(Place.HOME).opacity == 35
    assert again.wallpaper(Place.NOTEBOOK).file == "abc.jpg"
    assert again.wallpaper(Place.NOTEBOOK).focus == (0.2, 0.9)
    assert again.wallpaper(Place.HOME).file is None  # each place keeps its own


def test_unreadable_or_out_of_range_values_fall_back(tmp_path: Path) -> None:
    raw = _ini(tmp_path)
    raw.setValue(store.THEME.key, "purple")
    raw.setValue(store.TEXT_SIZE.key, "huge")
    raw.setValue(store.WALLPAPER[Place.HOME].dim.key, 95)
    raw.setValue(store.DRAG_HANDLES.key, "maybe")
    prefs = AppSettings(raw)
    assert prefs.get(store.THEME) is Theme.DARK
    assert prefs.get(store.TEXT_SIZE) == 16
    assert prefs.wallpaper(Place.HOME).dim == store.MAX_DIM  # clamped to 80%
    assert prefs.get(store.DRAG_HANDLES) is True


def test_a_new_install_reads_narrow(tmp_path: Path) -> None:
    prefs = AppSettings(_ini(tmp_path))
    prefs.keep_old_width(used_before=False)
    assert prefs.get(store.READER_WIDTH) is store.ReaderWidth.NARROW
    prefs.keep_old_width(used_before=True)  # its second start: the library is there now
    assert prefs.get(store.READER_WIDTH) is store.ReaderWidth.NARROW


@pytest.mark.parametrize("chosen", [None, *store.ReaderWidth])
def test_an_install_in_use_keeps_its_width(
    tmp_path: Path, chosen: store.ReaderWidth | None
) -> None:
    """Wide, unless the student chose one; Reset to defaults then gives Narrow, for good."""
    prefs = AppSettings(_ini(tmp_path))
    if chosen is not None:
        prefs.set(store.READER_WIDTH, chosen)
    prefs.keep_old_width(used_before=True)
    assert prefs.get(store.READER_WIDTH) is (chosen or store.ReaderWidth.WIDE)
    prefs.reset()
    prefs.keep_old_width(used_before=True)
    assert prefs.get(store.READER_WIDTH) is store.ReaderWidth.NARROW


def test_changed_fires_once_per_real_change() -> None:
    prefs = AppSettings()
    seen: list[str] = []
    prefs.changed.connect(seen.append)
    prefs.set(store.TEXT_SIZE, 18)
    prefs.set(store.TEXT_SIZE, 18)
    assert seen == [store.TEXT_SIZE.key]


def test_reset_restores_every_setting(tmp_path: Path) -> None:
    prefs = AppSettings(_ini(tmp_path))
    changed = {
        store.THEME: Theme.LIGHT,
        store.STYLE: StyleName.PAPERMINT,
        store.ACCENT: AccentName.TEAL,
        store.TRUE_BLACK: True,
        store.ANIMATIONS: False,
        store.INTERFACE_MOTION: store.Motion.REDUCED,
        store.TEXT_SIZE: 22,
        store.NOTE_FONT: "Arial",
        store.LANGUAGE_FONTS: '{"greek": "Arial"}',  # task 9.7
        store.SIDEBAR_START: store.SidebarStart.COLLAPSED,
        store.READER_WIDTH: store.ReaderWidth.WIDE,
        store.LINE_SPACING: store.LineSpacing.COMPACT,
        store.PAGE_TAGS: store.PageTags.NEVER,
        store.OPEN_AT: store.OpenAt.FIRST_CHAPTER,
        store.REMEMBER_COLLAPSED: False,
        store.PDF_DRAG_PAN: False,
        store.SYNC_VIEWS: False,
        store.LINK_SCROLL: True,  # task 8.6
        store.SHOW_BREADCRUMB: False,
        store.HOIST_SEARCH: store.HoistSearch.WHOLE,
        store.OUTLINE_DEPTH: store.OutlineDepth.TWO,
        store.BLANK_LENGTH: store.BlankLength.ANSWER,
        store.STUDY_TYPOS: False,
        store.NEW_CARDS: 5,  # task 8.18
        store.REVIEWS: 50,
        store.CARD_RETENTION: 85,
        store.LONGEST_WAIT: 90,
        store.GRADE_DATES: False,
        store.CARD_ORDER: store.CardOrder.MIXED,
        store.DRILLS_COUNT: True,  # task 8.8
        store.DRAG_HANDLES: False,
        store.SELECT_BLOCKS: False,
        store.ESCAPE_LEAVES_ROWS: True,
        store.CONFIRM_DELETE: False,
        store.SYMBOL_NAMES: False,  # task 7.22
        store.REMOVE_WATERMARKS: False,
        store.REMOVE_HEADERS: False,
        store.REMOVE_PAGE_NUMBERS: False,
        store.REMOVE_CONTENTS: False,
        store.REMOVE_SPEAKER_NOTES: False,  # task 8.5
        store.REVIEW_IMPORTS: True,
        store.HISTORY_DAYS: 30,
        store.HISTORY_MOST: 50,
        store.BIN_KEEP: 90,  # task 10.2
        store.EXPORT_FOLDER: ExportFolder.FIXED,
        store.EXPORT_FIXED_FOLDER: str(tmp_path),
        store.BACKUP_SCHEDULE: Schedule.WEEKLY,
        store.BACKUP_FOLDER: str(tmp_path),
        store.BACKUP_KEEP: 3,
        store.CARD_SIZE: store.CardSize.LARGE,  # task 9.18
        store.HOME_ROTATION: store.Rotation.SLIDESHOW,
        store.HOME_SET: "a.png|b.png",
        store.HOME_SPEED: 300,
        # Task 8.20: the notemate
        store.NOTEMATE_FILE: "abc.gif",
        store.NOTEMATE_IDLE_VARIANTS: "blink.gif|look.gif",  # task 8.21
        store.NOTEMATE_TYPING: "tap.gif",  # task 8.22
        store.NOTEMATE_HAPPY: "jump.gif|cheer.gif",
        store.NOTEMATE_SLEEPING: "zzz.gif",
        store.NOTEMATE_REACTIONS: False,
        store.NOTEMATE_LIVELINESS: store.Liveliness.LIVELY,  # task 9.14
        store.NOTEMATE_SHOWN: False,
        store.NOTEMATE_SIZE: 300,
        store.NOTEMATE_OPACITY: 50,
        store.NOTEMATE_CLICK_THROUGH: True,
        store.NOTEMATE_X: 0.25,
        store.NOTEMATE_Y: 0.0,
    }
    for setting, value in changed.items():
        prefs.set(setting, value)
    for place in Place:
        keys = store.WALLPAPER[place]
        prefs.set_wallpaper_file(place, "w.png", (0.1, 0.1))
        prefs.set(keys.opacity, 100)
        prefs.set(keys.dim, 0)
    prefs.set(store.TEXT_COLOUR, "#f3ead8")  # task 7.9: Customise
    for panel in store.PANELS.values():
        prefs.set(panel.colour, "#3b82f6")
        prefs.set(panel.opacity, 45)
    # Every setting in the store is covered here, so a new one cannot be forgotten.
    wallpaper_keys = {s.key for keys in store.WALLPAPER.values() for s in keys.all()}
    customise_keys = {s.key for s in store.CUSTOMISE_SETTINGS}
    covered = {s.key for s in changed} | wallpaper_keys | customise_keys
    assert covered == {s.key for s in ALL_SETTINGS}
    assert all(not prefs.is_default(s) for s in ALL_SETTINGS)

    seen: list[str] = []
    prefs.changed.connect(seen.append)
    prefs.reset()
    assert all(prefs.is_default(s) for s in ALL_SETTINGS)
    assert set(seen) == {s.key for s in ALL_SETTINGS}
    again = AppSettings(_ini(tmp_path))
    assert all(again.is_default(s) for s in ALL_SETTINGS)


def test_reset_keeps_view_state(tmp_path: Path) -> None:
    raw = _ini(tmp_path)
    raw.setValue("reader/collapsed/1", "3,4")
    raw.setValue("export/folder", str(tmp_path))
    AppSettings(raw).reset()
    assert raw.value("reader/collapsed/1") == "3,4"
    assert raw.value("export/folder") == str(tmp_path)


def test_cleanup_toggles_name_the_removal_reasons_kept() -> None:
    prefs = AppSettings()
    prefs.set(store.REMOVE_HEADERS, False)
    prefs.set(store.REMOVE_PAGE_NUMBERS, False)
    assert prefs.removed_kept() == {"header", "footer", "page_number"}


def test_export_folder_uses_the_chosen_folder_only_when_set_and_there(tmp_path: Path) -> None:
    prefs = AppSettings()
    last, chosen = tmp_path / "last", tmp_path / "chosen"
    last.mkdir()
    assert prefs.export_folder(last) == last
    prefs.set(store.EXPORT_FOLDER, ExportFolder.FIXED)
    prefs.set(store.EXPORT_FIXED_FOLDER, str(chosen))
    assert prefs.export_folder(last) == last  # not there (yet)
    chosen.mkdir()
    assert prefs.export_folder(last) == chosen


# Leftover files


def test_leftover_note_folders_and_staging_are_removed_at_start(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    book = repo.create_notebook("Physics")
    kept = repo.create_note(book.id, "Kept")
    note_dir(tmp_path, kept.id).mkdir(parents=True)
    (note_dir(tmp_path, kept.id) / "source.pdf").write_bytes(b"%PDF")
    orphan = tmp_path / NOTES_DIR / "999"
    (orphan / "images").mkdir(parents=True)
    (orphan / "images" / "a.png").write_bytes(b"x")
    other = tmp_path / NOTES_DIR / "not-a-note"  # not ours to judge
    other.mkdir()
    staging = tmp_path / STAGING_DIR / "import-1"
    staging.mkdir(parents=True)

    found = Leftovers(repo, tmp_path).remove()

    assert set(found) == {orphan, tmp_path / STAGING_DIR}
    assert not orphan.exists() and not (tmp_path / STAGING_DIR).exists()
    assert (note_dir(tmp_path, kept.id) / "source.pdf").is_file() and other.is_dir()


def test_a_folder_left_by_a_failed_delete_is_gone_after_the_next_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Physics").id, "Lecture")
    folder = note_dir(tmp_path, note.id)
    folder.mkdir(parents=True)
    (folder / "source.pdf").write_bytes(b"%PDF")
    # A sync tool holds the file: the delete leaves the folder behind, silently.
    monkeypatch.setattr("notes_helper.db.files.shutil.rmtree", lambda *a, **k: None)
    delete_note(repo, note.id, tmp_path)
    assert folder.is_dir()
    monkeypatch.undo()
    Leftovers(repo, tmp_path).remove()  # the next start
    assert not folder.exists()


# Import cleanup toggles


def test_a_cleanup_toggle_that_is_off_keeps_those_items(tmp_path: Path) -> None:
    pdf = lecture_pdf(tmp_path / "in")
    library = tmp_path / "library"
    plain = pipeline.read_file(pdf, library)
    kept = pipeline.read_file(pdf, library, keep={"page_number"})
    try:
        assert len(plain.review.left_out) == LECTURE_REMOVED
        numbers = [r for r in kept.review.removed if r.reason == "page_number"]
        assert numbers  # still listed, flagged for review
        assert all(kept.review.is_restored(r) for r in numbers)
        assert all(kept.review.can_remove_again(r) for r in numbers)
        assert len(kept.review.left_out) == LECTURE_REMOVED - len(numbers)
        texts = {n.content for top in kept.review.nodes for n in top.walk()}
        assert {"1", "2", "3", "4"} <= texts
        kept.review.remove_again(numbers[0])  # and can still be removed on review
        assert not kept.review.is_restored(numbers[0])
    finally:
        plain.discard()
        kept.discard()
