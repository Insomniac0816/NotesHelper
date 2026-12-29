"""Notebook operations that touch the library folder as well as the database.

The library folder sits next to the database and holds:

- ``notes/<note id>/``: each note's kept PDF and its pictures (see ``importer.pipeline``)
- ``covers/``: the cover gallery, shared by all notebooks
- ``wallpapers/``: the wallpaper gallery (task 5.2), kept apart from the covers
- ``themes/``: imported styles (task 7.19), one ``<name>.json`` each (``db.themes``)
- ``notemate/``: the copy of the notemate's picture (task 8.20), one file at most
- ``.importing/``: pictures of an import being read, until it is saved or thrown away

A failed delete (a file locked by a sync tool or antivirus on Windows) can leave a note's
folder behind, and a deleted picture leaves its file: ``db.cleanup`` clears them at the next
start, while the app is already in use. ``FILES_LOCK`` keeps it away from a file being reused.

A concept map board (task 8.11) has a folder like a note's, for the pictures it keeps: a row's
picture is copied there when its card is made the board's own, and before the note it belongs
to is deleted (task 9.1).

Paths stored in the database are relative to the library folder, with forward slashes.
"""

from __future__ import annotations

import contextlib
import filecmp
import os
import shutil
import threading
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import Final

from notes_helper.core.board import Board
from notes_helper.core.links import NOWHERE, outside_targets, repointed
from notes_helper.core.model import Notebook, TreeNode
from notes_helper.db.repository import NotFoundError, Repository

NOTES_DIR: Final = "notes"
IMAGES_DIR: Final = "images"  # in a note's folder: its pictures
COVERS_DIR: Final = "covers"
WALLPAPERS_DIR: Final = "wallpapers"
THEMES_DIR: Final = "themes"
NOTEMATE_DIR: Final = "notemate"
STAGING_DIR: Final = ".importing"
COPY_SUFFIX: Final = " (copy)"
# Held while files are reused or made without a write to the database under way, and by the
# clean-up at the start while it deletes some. Taken after the database's lock, never before.
FILES_LOCK: Final = threading.Lock()


def note_dir(library_dir: Path, note_id: int) -> Path:
    """The folder holding one note's files."""
    return library_dir / NOTES_DIR / str(note_id)


def unique_copy_name(repo: Repository, name: str) -> str:
    """The name for a copy of notebook ``name``: "<name> (copy)", or "<name> (copy 2)",
    "(copy 3)" and so on if a notebook has that name already (task 7.10)."""
    taken = {notebook.name for notebook in repo.list_notebooks()}
    candidate = name + COPY_SUFFIX
    number = 2
    while candidate in taken:
        candidate = f"{name} (copy {number})"
        number += 1
    return candidate


def duplicate_notebook(repo: Repository, notebook_id: int, library_dir: Path) -> Notebook:
    """Copy a notebook with all its notes, their nodes and their files (kept PDF and
    pictures). The copy is named "<name> (copy)", numbered if that name is taken
    (``unique_copy_name``), and uses the same cover photo, with the same focus point, and
    the same card colour (task 7.9), initials (task 9.6), font (task 9.8) and tags (task
    8.15), and its boards (task 8.11), whose placed cards point at the copied rows. A link to a
    row of the notebook leads to the copy of that row, and one to another notebook to where it
    did (task 9.9). Drafts are not copied: the copy holds the saved notes.

    All or nothing: if any step fails, the database is rolled back and the copied files
    are deleted.
    """
    source = repo.get_notebook(notebook_id)
    if source is None:
        raise NotFoundError(f"no notebook {notebook_id}")
    copied: list[Path] = []
    try:
        with repo.transaction():
            copy = repo.create_notebook(
                unique_copy_name(repo, source.name),
                source.cover,
                source.cover_focus,
                source.card_colour,
                source.initials,
                source.font,
            )
            for tag in repo.notebook_tags(notebook_id):  # task 8.15
                repo.set_notebook_tag(copy.id, tag.id, True)
            rows: dict[int, int] = {}  # each copied row's id, by its original's
            folders: list[tuple[str, str]] = []
            notes: list[int] = []

            def copy_files(old_id: int, new_id: int) -> tuple[str, str]:
                prefixes = (f"{NOTES_DIR}/{old_id}/", f"{NOTES_DIR}/{new_id}/")
                folders.append(prefixes)
                src_dir = note_dir(library_dir, old_id)
                if src_dir.is_dir():
                    dst_dir = note_dir(library_dir, new_id)
                    # A folder left by an earlier note with this id (deleted since) is not ours.
                    shutil.rmtree(dst_dir, ignore_errors=True)
                    copied.append(dst_dir)
                    shutil.copytree(src_dir, dst_dir)
                return prefixes

            for note in repo.list_notes(notebook_id):
                new = repo.create_note(copy.id, note.title)
                prefixes = copy_files(note.id, new.id)
                if note.source_file is not None:
                    repo.update_note(new.id, source_file=_moved(note.source_file, prefixes))
                for top in repo.load_tree(note.id):
                    _copy_subtree(repo, new.id, None, top, prefixes, rows)
                notes.append(new.id)
            _copy_links(repo, notebook_id, notes, rows)
            for new_id in notes:
                repo.add_version(new_id)  # a fresh history: the copy as it starts (6.1)
            boards = []
            for board in reversed(repo.list_boards(notebook_id)):  # the last changed last
                new_id = repo.create_board(copy.id, board.title).note_id
                copy_files(board.note_id, new_id)
                boards.append((board.note_id, new_id))
            for old_id, new_id in boards:  # one may show a picture in another's folder
                _copy_board(repo, old_id, new_id, rows, folders)
            return repo.get_notebook(copy.id) or copy
    except BaseException:
        for folder in copied:
            shutil.rmtree(folder, ignore_errors=True)
        raise


def _copy_subtree(
    repo: Repository,
    note_id: int,
    parent_id: int | None,
    item: TreeNode,
    prefixes: tuple[str, str],
    rows: dict[int, int],
) -> None:
    node = item.node
    new = repo.add_node(
        note_id,
        node.type,
        node.content,
        parent_id=parent_id,
        position=node.position,
        style=node.style,
        source_page=node.source_page,
        image_path=_moved(node.image_path, prefixes),
        marks=node.marks,
        graph=node.graph,
    )
    rows[node.id] = new.id
    for child in item.children:
        _copy_subtree(repo, note_id, new.id, child, prefixes, rows)


def _copy_links(
    repo: Repository, source_id: int, notes: Iterable[int], rows: Mapping[int, int]
) -> None:
    """The links in the copied ``notes``: those inside the notebook lead to the copied rows.
    Called once every note is copied, for a link may lead to a later one. A link to a deleted
    row of the notebook leads nowhere in the copy, also if that row comes back."""
    here = {note.id for note in repo.list_notes(source_id)}
    for note_id in notes:
        nodes = [item.node for top in repo.load_tree(note_id) for item in top.walk()]
        targets = outside_targets(nodes)
        lost = repo.lost_in(targets - rows.keys() - repo.link_targets(targets).keys())
        ids = {**rows, **{i: NOWHERE for i, was_in in lost.items() if was_in in here}}
        for node in nodes:
            if (marks := repointed(node.marks, ids)) != node.marks:
                repo.update_node(node.id, marks=marks)


def _copy_board(
    repo: Repository,
    note_id: int,
    new_id: int,
    rows: Mapping[int, int],
    folders: list[tuple[str, str]],
) -> None:
    """Copy a board onto ``new_id``, an empty one in the copied notebook. A placed card points
    at the copy of its row, or keeps the last text of a row that is gone."""
    board = repo.load_board(note_id)
    known = repo.placed_rows(board.sources())

    def picture(path: str | None) -> str | None:
        for prefixes in folders:  # in the folder of a note or board that was copied too
            if (moved := _moved(path, prefixes)) != path:
                return moved
        return path

    def copied(source: int) -> int | None:
        row = known.get(source)
        if row is not None and row.node_id in rows:
            return rows[row.node_id]
        # Gone, or in another notebook: a copy points at nothing outside itself.
        return repo.copy_lost_row(source, picture)

    cards = tuple(
        replace(
            card,
            id=-number,
            source=None if card.source is None else copied(card.source),
            image_path=picture(card.image_path),
        )
        for number, card in enumerate(board.cards, start=1)
    )
    ids = {card.id: new.id for card, new in zip(board.cards, cards, strict=True)}
    lines = tuple(replace(ln, start=ids[ln.start], end=ids[ln.end]) for ln in board.lines)
    repo.save_board(new_id, Board(board.title, cards, lines))


def _moved(path: str | None, prefixes: tuple[str, str]) -> str | None:
    """A path stored for the old note (``prefixes[0]``), as it is in its copy."""
    old, new = prefixes
    if path is None or not path.startswith(old):
        return path
    return new + path.removeprefix(old)


def normal_path(path: str) -> str:
    """A stored path in the form the clean-up compares: forward slashes."""
    return str(PurePosixPath(path.replace("\\", "/")))


def copy_picture(library_dir: Path, stored: str, note_id: int) -> str:
    """Copy the picture ``stored`` into the note's (or board's) own folder, and return its
    path there. A picture that is there already, or whose file is gone, stays as it is."""
    source = library_dir / PurePosixPath(normal_path(stored))
    folder = PurePosixPath(NOTES_DIR, str(note_id), IMAGES_DIR)
    if PurePosixPath(normal_path(stored)).is_relative_to(folder) or not source.is_file():
        return stored
    with FILES_LOCK:
        target, number = library_dir / folder / source.name, 2
        while target.exists() and not filecmp.cmp(source, target, shallow=False):
            target = target.with_name(f"{source.stem}-{number}{source.suffix}")
            number += 1
        if target.exists():  # maybe unused until now: a new date keeps the clean-up off it
            with contextlib.suppress(OSError):
                os.utime(target)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copyfile(source, target)
            except OSError:
                target.unlink(missing_ok=True)  # half a picture is none
                raise
    return str(folder / target.name)


def _delete_with_files(
    repo: Repository, delete: Callable[[], None], note_ids: Collection[int], library_dir: Path
) -> None:
    """``delete`` the notes and boards ``note_ids``, then their folders. First the pictures
    that boards still there show are copied into those boards' folders (task 9.1). If that
    fails, nothing is deleted."""
    folders = [PurePosixPath(NOTES_DIR, str(note_id)) for note_id in note_ids]
    with repo.transaction():
        delete()  # first: a placed row leaves its last picture as it goes
        moved = {
            stored: copy_picture(library_dir, stored, board_id)
            for stored, board_id in repo.board_pictures().items()
            if any(PurePosixPath(normal_path(stored)).is_relative_to(folder) for folder in folders)
        }
        repo.move_board_pictures({old: new for old, new in moved.items() if old != new})
    for note_id in note_ids:
        shutil.rmtree(note_dir(library_dir, note_id), ignore_errors=True)


def delete_notebook(repo: Repository, notebook_id: int, library_dir: Path) -> None:
    """Delete a notebook, its notes and boards, and their files. Its cover photo stays in the
    gallery."""
    ids = [note.id for note in repo.list_notes(notebook_id)]
    ids += [board.note_id for board in repo.list_boards(notebook_id)]
    _delete_with_files(repo, lambda: repo.delete_notebook(notebook_id), ids, library_dir)


def delete_note(repo: Repository, note_id: int, library_dir: Path) -> None:
    """Delete a note or a board, its nodes and its files (the kept original, its pictures)."""
    _delete_with_files(repo, lambda: repo.delete_note(note_id), [note_id], library_dir)
