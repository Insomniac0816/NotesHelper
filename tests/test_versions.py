"""Version history (task 6.1): pruning, storing, listing and restoring versions, and the
history size under Settings > Storage."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot

from notes_helper.core.dates import moment_text
from notes_helper.core.model import NodeType
from notes_helper.core.tree import Tree, drop_block, set_content
from notes_helper.core.versions import NoteVersion, Retention, format_time, versions_to_keep
from notes_helper.db import NotFoundError, Repository, connect
from notes_helper.db.cleanup import Leftovers
from notes_helper.db.files import duplicate_notebook, note_dir
from notes_helper.ui.reader.history_panel import item_text, restored_text
from notes_helper.ui.settings.page_storage import history_text
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)  # a Tuesday


def _version(id_: int, created: datetime, name: str | None = None) -> NoteVersion:
    return NoteVersion(id_, 1, format_time(created), name, "Note")


# Pruning


def test_every_version_of_the_last_seven_days_is_kept() -> None:
    versions = [_version(i, NOW - timedelta(hours=i * 7)) for i in range(1, 24)]  # < 7 days
    assert versions_to_keep(versions, NOW) == {v.id for v in versions}


def test_one_a_day_is_kept_for_a_month() -> None:
    day = NOW - timedelta(days=10)
    morning = _version(1, day.replace(hour=8))
    noon = _version(2, day.replace(hour=12))
    evening = _version(3, day.replace(hour=20))
    other_day = _version(4, day - timedelta(days=1))
    assert versions_to_keep([morning, noon, evening, other_day], NOW) == {3, 4}  # newest of each


def test_one_a_week_is_kept_after_a_month() -> None:
    monday = datetime(2026, 9, 7, 9, tzinfo=UTC)  # ISO week 37
    week = [_version(i, monday + timedelta(days=i)) for i in range(7)]  # Monday..Sunday
    next_monday = _version(10, monday + timedelta(days=7))
    kept = versions_to_keep([*week, next_monday], NOW)
    assert kept == {6, 10}  # Sunday's, the newest of week 37, and week 38's only one


def test_the_whole_pattern() -> None:
    hourly = [_version(i, NOW - timedelta(hours=i)) for i in range(1, 24 * 120, 3)]
    kept = [v for v in hourly if v.id in versions_to_keep(hourly, NOW)]
    recent = [v for v in kept if NOW - v.created < timedelta(days=7)]
    daily = [v for v in kept if timedelta(days=7) <= NOW - v.created < timedelta(days=30)]
    weekly = [v for v in kept if NOW - v.created >= timedelta(days=30)]
    assert len(recent) == len([v for v in hourly if NOW - v.created < timedelta(days=7)])
    assert len({v.created.date() for v in daily}) == len(daily)  # one per day
    assert 23 <= len(daily) <= 24  # the days from 7 to 30 days ago, part days included
    assert len({v.created.isocalendar()[:2] for v in weekly}) == len(weekly)  # one per week
    assert 12 <= len(weekly) <= 14  # about 90 days of weeks


def test_named_versions_are_always_kept() -> None:
    old = NOW - timedelta(days=400)
    named = _version(1, old, "Before the exam")
    newer_same_day = _version(2, old + timedelta(hours=1))
    same_week = _version(3, old + timedelta(hours=2))
    kept = versions_to_keep([named, newer_same_day, same_week], NOW)
    assert kept == {1, 3}  # the name does not stand in for the week's unnamed version


# The repository


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


def _note(repo: Repository) -> int:
    notebook = repo.create_notebook("Physics")
    note = repo.create_note(notebook.id, "Waves")
    top = repo.add_node(note.id, NodeType.CHAPTER, "Waves", source_page=1)
    repo.add_node(note.id, NodeType.LINE, "Amplitude", parent_id=top.id, source_page=1)
    return note.id


def _contents(tree: Tree) -> list[str]:
    return [node.content for node in tree.walk()]


def _tree(repo: Repository, note_id: int) -> Tree:
    return Tree.from_forest(repo.load_tree(note_id))


def test_save_adds_a_version_and_a_draft_does_not(repo: Repository) -> None:
    note_id = _note(repo)
    tree = _tree(repo, note_id)
    repo.save_draft(note_id, "Waves", tree)  # autosave
    assert repo.list_versions(note_id) == []
    repo.save_tree(note_id, set_content(tree, tree.children()[0].id, "Sound"), title="Sound")
    (version,) = repo.list_versions(note_id)
    assert version.title == "Sound" and version.name is None
    assert _contents(repo.version_tree(version.id)) == ["Sound", "Amplitude"]


def test_versions_are_listed_newest_first(repo: Repository) -> None:
    note_id = _note(repo)
    first = repo.add_version(note_id, now=NOW - timedelta(hours=2))
    second = repo.add_version(note_id, now=NOW - timedelta(hours=1))
    assert [v.id for v in repo.list_versions(note_id)] == [second.id, first.id]


def test_a_version_can_be_named(repo: Repository) -> None:
    note_id = _note(repo)
    version = repo.add_version(note_id)
    assert repo.rename_version(version.id, "  Before the exam ").name == "Before the exam"
    assert repo.rename_version(version.id, " ").name is None
    with pytest.raises(NotFoundError):
        repo.rename_version(999, "x")


def test_restore_adds_a_version_and_loses_none(repo: Repository) -> None:
    note_id = _note(repo)
    original = repo.add_version(note_id, now=NOW - timedelta(hours=3))
    tree = _tree(repo, note_id)
    line = tree.children(tree.children()[0].id)[0]
    edited = drop_block(tree, line.id)  # the line goes; restoring inserts it again
    repo.save_tree(note_id, edited, title="Changed", now=NOW - timedelta(hours=2))

    restored, new_ids = repo.restore_version(original.id, now=NOW - timedelta(hours=1))
    assert _contents(_tree(repo, note_id)) == ["Waves", "Amplitude"]
    assert repo.get_note(note_id).title == "Waves"  # type: ignore[union-attr]
    assert list(new_ids) == [line.id]  # inserted again (SQLite may give it the same id)
    versions = repo.list_versions(note_id)
    assert versions[0].id == restored.id and len(versions) == 3

    # The restore itself is undone by restoring the version before it.
    repo.restore_version(versions[1].id, now=NOW)
    assert _contents(_tree(repo, note_id)) == ["Waves"]
    assert repo.get_note(note_id).title == "Changed"  # type: ignore[union-attr]
    assert len(repo.list_versions(note_id)) == 4


def test_restore_keeps_a_state_no_version_holds_first(repo: Repository) -> None:
    note_id = _note(repo)
    original = repo.add_version(note_id, now=NOW - timedelta(hours=2))
    repo.add_node(note_id, NodeType.LINE, "Added before version history")  # not a version
    repo.restore_version(original.id, now=NOW)
    kept, *_ = [v for v in repo.list_versions(note_id) if v.id != original.id][1:]
    assert "Added before version history" in _contents(repo.version_tree(kept.id))
    assert len(repo.list_versions(note_id)) == 3  # original, the kept state, the restore


def test_saving_prunes_old_versions(repo: Repository) -> None:
    note_id = _note(repo)
    day = NOW - timedelta(days=12)
    for hour in (8, 10, 12):
        repo.add_version(note_id, now=day.replace(hour=hour))
    named = repo.add_version(note_id, now=day.replace(hour=9))
    repo.rename_version(named.id, "Kept")
    repo.add_version(note_id, now=NOW)
    times = [v.created_at for v in repo.list_versions(note_id)]
    assert times == [format_time(NOW), format_time(day.replace(hour=12)), named.created_at]


def test_deleting_a_note_deletes_its_versions(repo: Repository) -> None:
    note_id = _note(repo)
    repo.add_version(note_id)
    repo.delete_note(note_id)
    assert repo.history_size() == (0, 0)


def test_history_size(repo: Repository) -> None:
    note_id = _note(repo)
    assert repo.history_size() == (0, 0)
    repo.add_version(note_id)
    repo.add_version(note_id)
    count, size = repo.history_size()
    assert count == 2 and size > 100


def test_a_duplicated_note_starts_a_fresh_history(repo: Repository, tmp_path: Path) -> None:
    note_id = _note(repo)
    for hours in (3, 2, 1):
        repo.add_version(note_id, now=NOW - timedelta(hours=hours))
    notebook = repo.get_note(note_id).notebook_id  # type: ignore[union-attr]
    copy = duplicate_notebook(repo, notebook, tmp_path)
    (new_note,) = repo.list_notes(copy.id)
    (version,) = repo.list_versions(new_note.id)
    assert _contents(repo.version_tree(version.id)) == ["Waves", "Amplitude"]


def test_pictures_only_an_old_version_uses_survive_cleanup(
    repo: Repository, tmp_path: Path
) -> None:
    note_id = _note(repo)
    images = note_dir(tmp_path, note_id) / "images"
    images.mkdir(parents=True)
    for name in ("old.png", "unused.png"):
        (images / name).write_bytes(b"png")
    picture = repo.add_node(
        note_id, NodeType.IMAGE, "A wave", image_path=f"notes/{note_id}/images/old.png"
    )
    repo.add_version(note_id)
    repo.delete_node(picture.id)  # no node uses it now, only the version
    removed = Leftovers(repo, tmp_path).remove()
    assert images / "unused.png" in removed
    assert (images / "old.png").exists()


def test_history_size_text() -> None:
    assert history_text(0, 0) == "No versions yet. The versions of every note, together."
    assert history_text(1, 500).startswith("1 version, 500 bytes. ")
    assert history_text(12, 340 * 1024).startswith("12 versions, 340 KB. ")
    assert history_text(3, 5 * 1024 * 1024 + 1).startswith("3 versions, 5.0 MB. ")


def test_settings_storage_shows_the_history_size(qtbot: QtBot, tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note_id = _note(repo)
    repo.add_version(note_id)
    screen = SettingsScreen(
        AppSettings(QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)), tmp_path, repo
    )
    qtbot.addWidget(screen)
    screen.refresh()
    assert screen.storage.history_row.description_label.text().startswith("1 version, ")


def test_a_restore_says_which_version_it_copied_back(repo: Repository) -> None:
    note_id = _note(repo)
    named = repo.rename_version(repo.add_version(note_id, now=NOW - timedelta(days=2)).id, "Exam")
    unnamed = repo.add_version(note_id, now=NOW - timedelta(days=1))
    from_named, _ = repo.restore_version(named.id, now=NOW)
    assert (from_named.restored_from_at, from_named.restored_from_name) == (
        named.created_at,
        "Exam",
    )
    assert from_named.name is None  # a label, not a name: pruned like any other version
    from_unnamed, _ = repo.restore_version(unnamed.id, now=NOW)
    assert from_unnamed.restored_from == unnamed.created
    assert from_unnamed.restored_from_name is None
    assert repo.get_version(unnamed.id) is not None
    assert repo.add_version(note_id).restored_from is None  # a Save is not a restore


def test_restore_labels_in_the_list() -> None:
    source = NOW - timedelta(days=3)
    named = NoteVersion(5, 1, format_time(NOW), None, "Note", format_time(source), "Exam")
    unnamed = NoteVersion(6, 1, format_time(NOW), "Mine", "Note", format_time(source))
    when = moment_text(source)
    assert item_text(named) == f"{moment_text(NOW)}\nRestored from “Exam” ({when})"
    assert item_text(unnamed) == f"Mine\n{moment_text(NOW)}\nRestored from {when}"
    assert restored_text(_version(7, NOW)) is None


# Retention settings (task 6.15)


def test_keep_every_version_for_one_day_thins_the_rest_to_one_a_day() -> None:
    today = _version(1, NOW - timedelta(hours=2))
    today_too = _version(2, NOW - timedelta(hours=5))
    yesterday_late = _version(3, NOW - timedelta(days=2, hours=1))
    yesterday_early = _version(4, NOW - timedelta(days=2, hours=6))
    versions = [today, today_too, yesterday_late, yesterday_early]
    assert versions_to_keep(versions, NOW, Retention(recent_days=1)) == {1, 2, 3}
    assert versions_to_keep(versions, NOW, Retention(recent_days=7)) == {1, 2, 3, 4}


def test_keep_every_version_for_thirty_days() -> None:
    day = NOW - timedelta(days=20)
    versions = [_version(1, day.replace(hour=8)), _version(2, day.replace(hour=12))]
    assert versions_to_keep(versions, NOW) == {2}  # one a day after 7 days
    assert versions_to_keep(versions, NOW, Retention(recent_days=30)) == {1, 2}


def test_most_versions_per_note_drops_the_oldest_but_never_a_named_one() -> None:
    versions = [_version(i, NOW - timedelta(hours=i)) for i in range(1, 31)]
    named = _version(99, NOW - timedelta(days=200), "Before the exam")
    kept = versions_to_keep([*versions, named], NOW, Retention(most=20))
    assert kept == {*range(1, 21), 99}  # the 20 newest, and the named one on top
    assert versions_to_keep(versions, NOW, Retention(most=0)) == set(range(1, 31))  # no limit


def test_saving_prunes_with_the_retention_set_on_the_repository(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("N").id, "Note")
    repo.retention = Retention(most=20)
    for hour in range(25):
        repo.add_version(note.id, now=NOW + timedelta(hours=hour))
    assert len(repo.list_versions(note.id)) == 20


def test_pruning_every_note_applies_a_lower_limit_at_once(tmp_path: Path) -> None:
    """Cleanup v2 item 1: lowering the limit prunes notes never saved again."""
    repo = Repository(connect(tmp_path / "library.db"))
    book = repo.create_notebook("N").id
    notes = [repo.create_note(book, name).id for name in ("A", "B")]
    for note_id in notes:
        for hour in range(25):
            repo.add_version(note_id, now=NOW + timedelta(hours=hour))
    repo.retention = Retention(most=20)
    assert repo.prune_all_versions(now=NOW + timedelta(hours=25)) == 10
    assert [len(repo.list_versions(n)) for n in notes] == [20, 20]
