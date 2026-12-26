# Edge cases: audit (2026-12-15)

Each edge case on the list was checked against the code. Task 5.10 fixed the real risks.

## Already handled
- **Wallpaper or cover from outside the app folder**: the picture is copied into the app's
  managed folder, named by its hash (`ui/settings/wallpaper.py` `add()`, `ui/library/cover_gallery.py`).
  Moving or deleting the original, or restoring on another PC, does not break it.
- **Crash or power loss mid-edit**: the edit session is written to the `note_drafts` table,
  as the student types (`db/repository.py`). The reader restores it with a "recovered" message.
- **Special characters in titles**: `ui/reader/pdf_copy.safe_file_name` replaces
  `<>:"/\|?*` and control characters, removes a trailing dot or space, and handles
  reserved names like CON. Chinese and Malay text passes through unchanged.
- **Scanned PDFs and pages**: a page with no visible text, or only a full-page picture, is read
  by OCR (`importer/scan.py`, `importer/ocr.py`), and the new note says to check it. Text the
  model is unsure of, far smaller than the rest, or leaning (printed on something in a photo)
  is flagged, not dropped. A PDF with no text
  even in its pictures gets a message (`importer/items.py`). Vertical text is not supported.
- **Bad or missing values in settings.ini**: each key is read on its own
  (`ui/settings/store.py` `_bool`, `_int_in`), so a bad value falls back to that key's default.
- **Getting started sandbox**: hidden from the Notebooks screen and the import list, and reset at
  every start and every time it is opened (`ui/help/guide_notebook.py`). It is the only place an
  import still asks for a notebook, as nothing is imported into it.
- **Memory for large PDFs**: `ui/page_view.py` `PageImages` keeps at most `CACHED_PAGES`
  rendered pages, removing the oldest first.
- **Files of deleted notes and notebooks**: `db/files.py` `delete_note` and
  `delete_notebook`, plus `db/cleanup.py` at startup (folders of deleted notes and
  import staging). In edit mode, pasted pictures are synced against the tree (`core/toolbar.py` `sync`).

## Minor
- **Moving the window between screens with different display scaling**: rendering reads
  `devicePixelRatioF()` (`pdf_pane.py`, `node_row.py`). The worst case is one blurry
  repaint until the next zoom or scroll.
- **Multi-column or messy lecture PDFs**: `importer/layout.py` handles columns, and the review
  screen lets the student fix mistakes. Task 5.5 tests a 200-page deck.
- **Global search and the sandbox**: no caller searches across all notes today (the
  reader searches the open note). `Repository.search` takes `skip_notebook`: a search with
  `note_id=None` passes the Getting started notebook's id (`ui/help/guide_notebook.guide_id`).

## Real risks (fixed in task 5.10)
1. **"database is locked"**: `db/connection.py` opens every connection with `timeout=10`
   and `PRAGMA busy_timeout = 10000` (the backup's snapshot connection too), so a write
   waits for a background backup or import instead of failing.
2. **Two copies of the app at once**: `single_instance.py` holds a `QLockFile` in the data
   folder and listens on a `QLocalServer`. A second launch asks the first copy to bring its
   window to the front, then exits. A lock left by a crash is taken over; the lock is let go
   before a restore restarts the app.
3. **Unused pictures pile up**: `db/cleanup.py` also deletes, at startup, the files in
   `notes/<id>/images/` that no node, draft or version refers to. Since task 9.2 it runs in a
   worker while the app is in use, and takes only what was there and unused at the start.
