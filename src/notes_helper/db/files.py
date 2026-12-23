"""Notebook operations that touch the library folder as well as the database.

The library folder sits next to the database and holds:

- ``notes/<note id>/``: each note's kept PDF and its pictures (see ``importer.pipeline``)
- ``covers/``: the cover gallery, shared by all notebooks
- ``wallpapers/``: the wallpaper gallery (task 5.2), kept apart from the covers
- ``themes/``: imported styles (task 7.19), one ``<name>.json`` each (``db.themes``)
- ``notemate/``: the copy of the notemate's picture (task 8.20), one file at most
- ``.importing/``: pictures of an import being read, until it is saved or thrown away

A failed delete (a file locked by a sync tool or antivirus on Windows) can leave a note's
folder behind; ``remove_leftovers()`` clears such folders, and the staging folder of an
import that never finished, at the next start. It also deletes pictures no node and no
draft uses any more (task 5.10): a picture block deleted in an edit session after its
picture was saved leaves its file behind, and every backup would carry it.

Paths stored in the database are relative to the library folder, with forward slashes.
"""

from __future__ import annotations

import contextlib
import shutil
from pathlib import Path, PurePosixPath
from typing import Final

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
    the same card colour (task 7.9) and tags (task 8.15). Drafts are not copied: the copy
    holds the saved notes.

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
            )
            for tag in repo.notebook_tags(notebook_id):  # task 8.15
                repo.set_notebook_tag(copy.id, tag.id, True)
            for note in repo.list_notes(notebook_id):
                new = repo.create_note(copy.id, note.title)
                prefixes = (f"{NOTES_DIR}/{note.id}/", f"{NOTES_DIR}/{new.id}/")
                if note.source_pdf is not None:
                    repo.update_note(new.id, source_pdf=_moved(note.source_pdf, prefixes))
                for top in repo.load_tree(note.id):
                    _copy_subtree(repo, new.id, None, top, prefixes)
                repo.add_version(new.id)  # a fresh history: the copy as it starts (6.1)
                src_dir = note_dir(library_dir, note.id)
                if src_dir.is_dir():
                    dst_dir = note_dir(library_dir, new.id)
                    # A folder left by an earlier note with this id (deleted since) is not ours.
                    shutil.rmtree(dst_dir, ignore_errors=True)
                    copied.append(dst_dir)
                    shutil.copytree(src_dir, dst_dir)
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
    for child in item.children:
        _copy_subtree(repo, note_id, new.id, child, prefixes)


def _moved(path: str | None, prefixes: tuple[str, str]) -> str | None:
    """A path stored for the old note (``prefixes[0]``), as it is in its copy."""
    old, new = prefixes
    if path is None or not path.startswith(old):
        return path
    return new + path.removeprefix(old)


def remove_leftovers(repo: Repository, library_dir: Path) -> list[Path]:
    """At startup: delete every ``notes/<id>/`` folder whose note no longer exists, the
    ``.importing/`` staging folder (no import runs yet), and every file in a note's
    ``images/`` folder that no node and no draft refers to. Startup has no live undo
    history, so no Undo can bring such a picture back. Files still locked stay, to be
    tried again next time. Returns the folders and pictures found."""
    found: list[Path] = []
    unused: list[Path] = []
    notes = library_dir / NOTES_DIR
    if notes.is_dir():
        known = repo.note_ids()
        used = {_normal(path) for path in repo.image_paths()}
        for folder in notes.iterdir():
            if not folder.is_dir() or not folder.name.isdigit():
                continue
            if int(folder.name) not in known:
                found.append(folder)
                continue
            images = folder / IMAGES_DIR
            if images.is_dir():
                stored = PurePosixPath(NOTES_DIR, folder.name, IMAGES_DIR)
                unused += [
                    file
                    for file in images.iterdir()
                    if file.is_file() and str(stored / file.name) not in used
                ]
    staging = library_dir / STAGING_DIR
    if staging.is_dir():
        found.append(staging)
    for folder in found:
        shutil.rmtree(folder, ignore_errors=True)
    for file in unused:
        with contextlib.suppress(OSError):  # locked: next time
            file.unlink()
    return found + unused


def _normal(path: str) -> str:
    """A stored path in the form ``remove_leftovers`` compares: forward slashes."""
    return str(PurePosixPath(path.replace("\\", "/")))


def delete_notebook(repo: Repository, notebook_id: int, library_dir: Path) -> None:
    """Delete a notebook, its notes and their files. Its cover photo stays in the gallery."""
    note_ids = [note.id for note in repo.list_notes(notebook_id)]
    repo.delete_notebook(notebook_id)
    for note_id in note_ids:
        shutil.rmtree(note_dir(library_dir, note_id), ignore_errors=True)


def delete_note(repo: Repository, note_id: int, library_dir: Path) -> None:
    """Delete a note, its nodes and its files (the kept PDF and its pictures)."""
    repo.delete_note(note_id)
    shutil.rmtree(note_dir(library_dir, note_id), ignore_errors=True)
