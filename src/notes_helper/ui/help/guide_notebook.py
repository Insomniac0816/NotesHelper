"""The Getting started notebook (task 5.3): a sandbox the student opens from Help.

It is a real notebook made of real nodes, so everything in the app works in it, and the
student can try anything there. But it is not one of their notebooks:

- it is hidden from the Notebooks screen and the import form's notebook list, and opens
  only from Help (the rail's "?" or F1);
- it is thrown away and made again, clean, at every start of the app and every time it is
  opened from outside it (``reset_guide``), so whatever the student did there is gone,
  and it always has the app's latest guide, with the keys in use now.

Its id is kept in the settings (``store.GUIDE_NOTEBOOK``). The keys written in it come
from the shortcut table when it is made, so they match the platform and any keys the
student recorded.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from notes_helper.core.guide import EDITING_TITLE, guide_notes
from notes_helper.core.model import Notebook
from notes_helper.db.files import delete_notebook
from notes_helper.db.guide import create_guide_notebook
from notes_helper.db.repository import Repository
from notes_helper.ui import shortcuts
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings

# The guide's screenshots, taken by ``tools/guide_pictures.py`` (task 9.18).
PICTURES_DIR: Final = Path(__file__).resolve().parent / "pictures"


def keys_text(name: str, *, mac: bool | None = None) -> str:
    """The keys of shortcut ``name`` as text, every form shown: "Ctrl+S", "↑ / ↓"."""
    item = shortcuts.shortcut(name)
    return " / ".join(shortcuts.tip_text(form, mac=mac) for form in shortcuts.shown_forms(item))


def mouse_text(action: str, *, mac: bool | None = None) -> str:
    """A mouse action written like keys: "Ctrl+Click" on Windows, "⌘Click" on macOS."""
    return shortcuts.tip_text(action, mac=mac)


def guide_notebook(repo: Repository, prefs: AppSettings | None) -> Notebook | None:
    """The Getting started notebook, if there is one."""
    notebook_id = prefs.get(store.GUIDE_NOTEBOOK) if prefs is not None else 0
    return repo.get_notebook(notebook_id) if notebook_id else None


def guide_id(repo: Repository, prefs: AppSettings | None) -> int | None:
    """The Getting started notebook's id, if there is one: the notebook to hide."""
    found = guide_notebook(repo, prefs)
    return found.id if found is not None else None


def reset_guide(repo: Repository, prefs: AppSettings, library_dir: Path) -> Notebook:
    """Throw the guide away as the student left it (its notes, drafts and pictures) and
    make it again from the app's guide, clean. Returns the new notebook."""
    old = guide_notebook(repo, prefs)
    if old is not None:
        delete_notebook(repo, old.id, library_dir)
    notebook = create_guide_notebook(
        repo, guide_notes(keys_text, mouse_text), library_dir=library_dir, pictures=PICTURES_DIR
    )
    prefs.set(store.GUIDE_NOTEBOOK, notebook.id)
    return notebook


def editing_note_id(repo: Repository, notebook_id: int) -> int | None:
    """The guide's editing chapter (the note titled "Edit mode"), or else its first note."""
    notes = repo.list_notes(notebook_id)
    found = next((n for n in notes if n.title == EDITING_TITLE), None)
    if found is None and notes:
        found = notes[0]
    return found.id if found is not None else None
