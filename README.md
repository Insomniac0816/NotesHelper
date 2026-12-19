# Notes Helper

An offline desktop notebook app for students. Import a lecture PDF and get a clean, editable
tree of notes (chapters, headings, blocks, lines and pictures). Read it, search it, fix it up,
and export it as Markdown.

**Version 1.1** for Windows; macOS is coming soon. Free and open source
([MIT License](LICENSE)).
Everything stays on your computer: no accounts, no internet, no telemetry.

![The Notebooks screen](docs/screenshots/notebooks.png)

## What it does

- **Imports lecture PDFs** (slides or handouts) and turns them into a tree of notes, using
  font size, numbering, bullets and indentation. Slides with the same title ("Memory",
  "Memory (cont.)") become one heading. Every row remembers the page it came from.
- **Cleans up the PDF**: it leaves out watermarks, headers, footers, page numbers, the table of
  contents, and hidden text. Nothing is thrown away silently: you review what was left out
  and restore anything you want back.
- **Keeps the original PDF** with the note, so you can show it beside the note (Split), across
  the window (PDF only), or in your own PDF viewer.
- **Reader** with a sidebar of notes, folding sections and search in the note.
- **Editor**: type in place, indent and outdent, Move under..., drag to reorder, text size and
  colour, pictures, undo and redo, autosave, then Save or Cancel.
- **Formatting and tables** (new in 1.1): bold, italic, code and formulas inside a line,
  highlights in five colours, tables, quick insert keys, and copy, cut and paste of rows.
- **Focus mode and outline** (new in 1.1): show one part of a note on its own, or jump around
  with an outline of its chapters and headings.
- **Study mode** (new in 1.1): hide highlighted words and fill them in to test yourself.
- **Version history** (new in 1.1): every Save keeps a version you can read or restore, and
  undo goes back past a Save.
- **Blank notes**: write a note from scratch, with no PDF.
- **Exports Markdown** with the pictures in an images folder.
- **Backups**: back up now or on a schedule, and restore from a backup.
- Dark, light or system theme, notebook covers and wallpapers, the font of your notes, and
  keys you can change. Settings has a search bar to find any setting.

| Review an import | Read | Edit |
|---|---|---|
| ![The review screen](docs/screenshots/review.png) | ![The reader](docs/screenshots/reader.png) | ![Edit mode](docs/screenshots/edit-mode.png) |

## Install

Download the installer for your computer from the
[Releases page](https://github.com/Insomniac0816/NotesHelper/releases):

| Computer | File |
|----------|------|
| Windows 10 or 11 (64-bit) | `NotesHelper-1.1.0-windows-x64-setup.exe` |
| Mac with Apple silicon (M1 or later), macOS 14 Sonoma or later | Coming soon |
| Mac with an Intel processor, macOS 14 Sonoma or later | Coming soon |

The app needs about 100 MB of disk space, plus room for your notes.

### Windows

1. Run `NotesHelper-1.1.0-windows-x64-setup.exe`.
2. The app is not signed yet, so Windows may show **"Windows protected your PC"**. Choose
   **More info**, then **Run anyway**.
3. Follow the installer. By default it installs for you only, with no administrator prompt.
   It shows the licence (MIT): choose **I accept the agreement**, then **Next**. Tick "Create
   a desktop shortcut" if you want one. At the end, leave **Launch Notes Helper** ticked and
   choose **Finish**.

To update, run the new installer: it installs over the old version and keeps your notebooks.
To uninstall, find Notes Helper in **Settings > Apps** and choose **Uninstall**. Your
notebooks stay in the data folder (see [Privacy and your data](#privacy-and-your-data)) until
you delete it yourself.

### macOS (coming soon)

The macOS version is not released yet. When it is, there will be one `.dmg` file for Macs with
Apple silicon and one for Intel Macs. Not sure which Mac you have? Apple menu > **About This
Mac**: "Chip: Apple M…" means Apple silicon, "Processor: Intel…" means Intel.

1. Open the `.dmg` file and drag **Notes Helper** into the **Applications** folder.
2. The app is not notarised by Apple yet, so the first time you open it macOS says it "cannot be
   opened" or "cannot be verified".
   - macOS 15 Sequoia and later: choose **Done**, then open **System Settings > Privacy &
     Security**, scroll down to the message about Notes Helper, choose **Open Anyway** and
     confirm with your password.
   - macOS 14 Sonoma: Control-click (or right-click) Notes Helper in Applications, choose
     **Open**, then **Open** again.

   You only need to do this once.

To update, drag the new version into Applications and replace the old one. To uninstall, drag
Notes Helper from Applications to the Trash. Your notebooks stay in the data folder until you
delete it yourself.

## Quick start

The app has a sandbox notebook that shows all of this: **Help (the ? on the left, or F1) >
Getting started**. Try anything in it; it starts again clean each time you open it.

1. **Make a notebook.** A notebook is a subject, such as Physics. On the Notebooks screen,
   choose **+ New Notebook** (Ctrl+N; ⌘N on a Mac) and give it a name.
2. **Import a PDF.** Drop a lecture PDF anywhere on the window, or open the notebook and choose
   **+ > Import PDF...**. Pick the notebook and choose **Import**. A big PDF takes a moment;
   you can cancel at any time. A scanned PDF (pictures of pages, with no text you can select)
   can't be imported yet.
3. **Review it.** The review screen shows the new tree, the original page and the list of
   what the import left out (watermarks, headers, page numbers, the contents page). Click an
   item to see it on the page; **Restore** puts it back into the note. Choose **Save note**
   (Ctrl+S) to add the note to the notebook, or **Back** to leave without saving.
4. **Read and search.** Open the note from the sidebar. Fold sections with their arrows. Type
   in the search bar to highlight every match, then press Enter for the next match and
   Shift+Enter for the one before. A row's page tag shows its original page; Ctrl+\\ steps
   through Notes only, Split and PDF only.
5. **Edit.** The import is a best guess, so expect to fix a few rows. Press the pencil (Ctrl+E)
   and click any text to type. Select rows (click, Shift+click, Ctrl+click) and use the edit
   bar: Indent, Outdent, Move under..., text size and colour, Delete. Drag a row by its handle
   to move it. Ctrl+Z undoes; the editing guide (F1 while editing) lists every action.
   Autosave keeps a draft as you type, so closing the app loses nothing.
6. **Save or Cancel.** **Save** (Ctrl+S) keeps your changes and leaves edit mode. **Cancel**
   puts the note back as it was at the last Save.
7. **Export Markdown.** In the sidebar, open the **⋮** menu beside the note's name and choose
   **Export as Markdown...**. Pick a name and folder and choose **Export**. You get a `.md`
   file and an images folder beside it. Markdown has no colours or text sizes, so keep working
   in the app: the export is a copy.
8. **Back up.** Open **Settings** (the gear on the left, or Ctrl+,) **> Storage**. **Back
   up...** saves your whole library (notebooks, PDFs, pictures and settings) as one `.zip`
   file. Under **Automatic backups**, choose Daily or Weekly and a folder. **Restore...**
   replaces your library with a backup and restarts the app.

On a Mac, use ⌘ wherever this README says Ctrl.

## Keyboard shortcuts

| Keys (Windows) | Keys (macOS) | What they do |
|----------------|--------------|--------------|
| Ctrl+N | ⌘N | New notebook (on the Notebooks screen) |
| Enter / Shift+Enter | Return / Shift+Return | Next / previous search match |
| Ctrl+E | ⌘E | Edit the note; again to save and stop |
| Ctrl+S | ⌘S | Save changes and leave edit mode |
| Ctrl+Z | ⌘Z | Undo |
| Ctrl+Shift+Z or Ctrl+Y | ⌘⇧Z | Redo |
| Ctrl+Shift+M | ⌘⇧M | Move under... (choose a new parent for the selected rows) |
| Ctrl+Shift+↑ / ↓ | ⌘⇧↑ / ↓ | Move the selected rows up or down |
| Ctrl+\\ | ⌘\\ | Notes only, Split or PDF only |
| Alt+→ / Alt+← | ⌥→ / ⌥← | Focus on the selected part / step back out |
| Ctrl+Shift+O | ⌘⇧O | Show or hide the outline |
| Ctrl+B, Ctrl+I | ⌘B, ⌘I | Bold, italic (in edit mode) |
| Ctrl+Shift+H | ⌘⇧H | Highlight (in edit mode) |
| Ctrl+PgUp / PgDn | ⌘PgUp / PgDn | Previous / next note |
| Ctrl+, | ⌘, | Open Settings; again to go back |
| F1 | F1 | Help; in edit mode, the editing guide |

Every shortcut is listed in **Help > Keyboard shortcuts**, and you can change them in
**Settings > Shortcuts**.

## Not in version 1.1

- **Scanned PDFs**: there is no text recognition (OCR), so a PDF without a text layer can't be
  imported.
- **PowerPoint (PPTX) and Word (DOCX) files**: save them as PDF first, then import the PDF.
- **PDF export**: export to Markdown instead.
- The import is not always right: every lecture is laid out differently. Check the note
  against the original page (Split helps) and fix it in edit mode.

## Privacy and your data

Notes Helper makes no network calls: no accounts, no sync, no updates check and no telemetry.
Your notes never leave your computer unless you export or back them up somewhere yourself.

Everything the app keeps (the database with your notebooks and notes, a copy of each imported
PDF, pictures and settings) is in one data folder:

| System | Data folder |
|--------|-------------|
| Windows | `%APPDATA%\Notes Helper` (usually `C:\Users\<you>\AppData\Roaming\Notes Helper`) |
| macOS | `~/Library/Application Support/Notes Helper` |

**Settings > Storage > Open folder** opens it. Markdown exports go to the folder you choose
(your Documents folder at first). Backups go where you save them; automatic backups go to the
folder you choose in Settings, which keeps the most recent ones and deletes older automatic
backups there. Uninstalling the app does not delete the data folder.

## Reporting problems

Found a bug or want a feature? In the app, open Settings > About and press
**Report a problem** or **Request a feature**: it opens the
[GitHub Issues page](https://github.com/Insomniac0816/NotesHelper/issues) in your browser.
Say what you did, what you expected, and the version shown in About. Don't attach notebooks
or PDFs that are private. The app sends nothing on its own.

## Licence

Notes Helper is released under the [MIT License](LICENSE).

The app bundles open-source libraries, among them Qt and PySide6 (LGPL 3.0) and PDFium with
pypdfium2 (BSD and Apache 2.0). See [THIRD-PARTY-NOTICES.md](installers/THIRD-PARTY-NOTICES.md)
for the full list. The licence texts are installed with the app, in the `licenses` folder of
the install folder on Windows and in `Notes Helper.app/Contents/Resources/licenses` on macOS.

---

## Development

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 for you if needed.
The app targets Windows and macOS.

```sh
uv sync                                # install dependencies and dev tools into .venv
uv run python -m notes_helper          # run the app
uv run pytest                          # tests
uv run ruff check                      # lint
uv run ruff format --check             # format check (fix with: uv run ruff format)
uv run mypy                            # strict type check of src and tests
uv run python tools/progress.py        # tasks done, next task, mismatches
```

Other tools:

```sh
uv run python tools/dump_pdf.py LECTURE.pdf     # what the importer sees on each page
uv run python tools/perf_import.py --synthetic   # time each import stage (docs/performance.md)
```

### Building the installers

PyInstaller does not cross-compile, so build the Windows app on Windows and the macOS app on a
Mac. The version comes from `pyproject.toml` only. Full steps, one-time setup and the
clean-machine checklist are in [installers/README.md](installers/README.md).

```powershell
# Windows, in PowerShell, from the repository root
powershell -ExecutionPolicy Bypass -File installers\windows\build.ps1
```

```sh
# macOS, in Terminal, from the repository root
bash installers/macos/build.sh
```

The scripts install PyInstaller from the `build` dependency group. A plain `uv sync` removes it
again, which is fine.

### Layout

| Path | What is there |
|------|---------------|
| `src/notes_helper/core/` | Node model, tree operations, undo history, help content (no Qt) |
| `src/notes_helper/importer/` | PDF pipeline: extraction, clean-up, layout (no Qt) |
| `src/notes_helper/db/` | SQLite storage, numbered migrations, export, backup |
| `src/notes_helper/ui/` | Qt widgets: library, reader, editor, settings, help, theme |
| `installers/` | PyInstaller specs, Inno Setup script, build scripts, licence notices |
| `fixtures/` | Sample PDFs used by the tests, kept locally only (see below) |
| `docs/design/` | UI mockups, the reference for how screens look |
| `docs/screenshots/` | The screenshots in this README |
| `tasks/` | One file per task in `TASKS.md`, with its "Done when" checks |
| `tools/` | Developer scripts (progress report, PDF dump, import timing) |

The node tree in SQLite is the source of truth. Markdown is only an export format, because it
can't hold colour, size or stable node ids.

### Fixtures

The sample lecture PDFs and their expected output are not in git, because lecture material is
usually copyrighted. Keep your own copies in `fixtures/`. Tests that need a missing PDF are
skipped. [fixtures/README.md](fixtures/README.md) lists the kinds of PDF needed, and
`fixtures/expected/SCHEMA.md` describes the expected-output format.

Screenshots for this README come from the Getting started notebook or a PDF you made
yourself, never from a fixture or a real lecture: no lecturer, university or course names.

### Contributing

Work through `TASKS.md` one task at a time; ideas for after v1 are in `LATER.md`. A task is
ticked only when its check passes and the "Done when" boxes in its `tasks/T<n>-*.md` file are
ticked too (`tests/test_progress.py` checks this). Ask before adding a dependency. GPL and AGPL
runtime libraries, including PyMuPDF, are not used. Contributions are accepted under the MIT
License.
