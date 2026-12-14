"""Notebook operations that touch the library folder as well as the database.

The library folder sits next to the database and holds:

- ``notes/<note id>/``: each note's kept PDF and its pictures (see ``importer.pipeline``)
- ``covers/``: the cover gallery, shared by all notebooks

Paths stored in the database are relative to the library folder, with forward slashes.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Final

from notes_helper.core.model import Notebook, TreeNode
from notes_helper.db.repository import NotFoundError, Repository

NOTES_DIR: Final = "notes"
COVERS_DIR: Final = "covers"
COPY_SUFFIX: Final = " (copy)"


def note_dir(library_dir: Path, note_id: int) -> Path:
    """The folder holding one note's files."""
    return library_dir / NOTES_DIR / str(note_id)


def duplicate_notebook(repo: Repository, notebook_id: int, library_dir: Path) -> Notebook:
    """Copy a notebook with all its notes, their nodes and their files (kept PDF and
    pictures). The copy is named "<name> (copy)" and uses the same cover photo, with the
    same focus point.

    All or nothing: if any step fails, the database is rolled back and the copied files
    are deleted.
    """
    source = repo.get_notebook(notebook_id)
    if source is None:
        raise NotFoundError(f"no notebook {notebook_id}")
    copied: list[Path] = []
    try:
        with repo.transaction():
            copy = repo.create_notebook(source.name + COPY_SUFFIX, source.cover, source.cover_focus)
            for note in repo.list_notes(notebook_id):
                new = repo.create_note(copy.id, note.title)
                prefixes = (f"{NOTES_DIR}/{note.id}/", f"{NOTES_DIR}/{new.id}/")
                if note.source_pdf is not None:
                    repo.update_note(new.id, source_pdf=_moved(note.source_pdf, prefixes))
                for top in repo.load_tree(note.id):
                    _copy_subtree(repo, new.id, None, top, prefixes)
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
    )
    for child in item.children:
        _copy_subtree(repo, note_id, new.id, child, prefixes)


def _moved(path: str | None, prefixes: tuple[str, str]) -> str | None:
    """A path stored for the old note (``prefixes[0]``), as it is in its copy."""
    old, new = prefixes
    if path is None or not path.startswith(old):
        return path
    return new + path.removeprefix(old)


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
