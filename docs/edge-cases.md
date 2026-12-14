# Edge cases: audit (2026-12-15)

Each edge case on the list was checked against the code. Task 5.10 covers the real risks.

## Already handled
- **Wallpaper or cover from outside the app folder**: the picture is copied into the app's
  managed folder, named by its hash (`ui/settings/wallpaper.py` `add()`, `ui/library/cover_gallery.py`).
  Moving or deleting the original, or restoring on another PC, does not break it.
- **Crash or power loss mid-edit**: the edit session is written to the `note_drafts` table,
  even when autosave is off (`db/repository.py`). The reader restores it with a "recovered" message.
- **Special characters in titles**: `ui/reader/pdf_copy.safe_file_name` replaces
  `<>:"/\|?*` and control characters, removes a trailing dot or space, and handles
  reserved names like CON. Chinese and Malay text passes through unchanged.
- **Scanned or no-text PDFs**: the importer shows "scanned PDF not supported yet", also
  for a PDF made only of full-page pictures (`importer/extract.py`, `importer/items.py`).
- **Bad or missing values in settings.ini**: each key is read on its own
  (`ui/settings/store.py` `_bool`, `_int_in`), so a bad value falls back to that key's default.
- **Getting started sandbox**: hidden from the Notebooks screen, the import list and the
  default notebook setting, and reset at every start and every time it is opened (`ui/help/guide_notebook.py`).
- **Memory for large PDFs**: `ui/page_view.py` `PageImages` keeps at most `CACHED_PAGES`
  rendered pages, removing the oldest first.
- **Files of deleted notes and notebooks**: `db/files.py` `delete_note` and
  `delete_notebook`, plus `remove_leftovers` at startup (folders of deleted notes and
  import staging). In edit mode, pasted pictures are synced against the tree (`core/toolbar.py` `sync`).

## Minor
- **Moving the window between screens with different display scaling**: rendering reads
  `devicePixelRatioF()` (`pdf_pane.py`, `node_row.py`). The worst case is one blurry
  repaint until the next zoom or scroll.
- **Multi-column or messy lecture PDFs**: `importer/layout.py` handles columns, and the review
  screen lets the student fix mistakes. Task 5.5 tests a 200-page deck.
- **Global search and the sandbox**: `Repository.search` does not leave out the guide
  notebook. This matters only if some caller searches with `note_id=None`.

## Real risks (task 5.10)
1. **"database is locked"**: `db/connection.py` turns on WAL but keeps sqlite3's default
   5 s wait. Background backups and imports open their own connections.
2. **Two copies of the app at once**: there is no single-instance guard. Two windows would
   write to the same `library.db` and `settings.ini`, and both would run automatic backups.
3. **Unused pictures pile up**: after Save, deleting a picture block in a later edit
   session leaves its file in `notes/<id>/images/`, and every backup includes it.
