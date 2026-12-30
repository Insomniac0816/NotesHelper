# Notes Helper

An offline desktop notebook app for students. Import a lecture (PDF, PowerPoint or Word) and get
a clean, editable tree of notes (chapters, headings, blocks, lines and pictures). Read it, search
it, fix it up, study from it with flashcards and concept maps, and export it as Markdown or PDF.

**Version 1.4** for Windows; an experimental macOS build, not yet tested on a Mac. Free and open source
([MIT License](LICENSE)).
Everything stays on your computer: no accounts, no internet, no telemetry.

![The Notebooks screen](docs/screenshots/notebooks.png)

## What it does

- **Imports lectures**: PDFs (slides or handouts), and PowerPoint (.pptx) and Word (.docx) files.
  Each becomes a tree of notes, using the file's own titles or the font size, numbering, bullets
  and indentation. Import several files at once, each as its own note. In a PDF, slides with the
  same title ("Memory", "Memory (cont.)") become one heading, and every row remembers the page it
  came from. New in 1.4: tables with drawn lines in a PDF become tables, and bar, line and pie
  charts in PowerPoint and Word files become charts you can change.
- **Reads scanned PDFs**: pages that are only pictures are read on your computer, in
  printed English, Simplified Chinese and Traditional Chinese.
- **Cleans up the file**: it leaves out watermarks, headers, footers, page numbers, the table of
  contents, and hidden text. Nothing is thrown away silently: the new note says how many items
  were left out, and you can turn on a review screen to restore items before the note is saved.
- **Keeps the original file** with the note. A PDF can be shown beside the note (Split), across
  the window (PDF only), or in your own PDF viewer. Crop part of a page into the note as a picture
  or as text, link a row to a page yourself, and let the note and the PDF scroll together.
- **Reader** with a sidebar of notes, folding sections and search in the note, or in every note
  at once. New in 1.4: highlight while you read, and fill the screen with the note.
- **Links between notes** (new in 1.4): type `[[` and the name of a heading in any note. A heading
  that is linked to shows where the links are.
- **Editor**: type in place, indent and outdent, Move under…, drag to reorder, text size and
  colour, pictures, undo and redo. Leaving a note saves it.
- **Formatting and tables**: bold, italic, code and formulas inside a line, highlights in five
  colours, quick insert keys, copy, cut and paste of rows, callouts (a coloured box for a
  note, definition, tip, important point or warning), and tables with columns you can size and
  lines inside a cell.
- **Charts and geometry diagrams** (new in 1.4): bar, line and pie charts from your own numbers or
  from a table, and points, lines, circles and angles that stay joined when you move them.
- **Focus mode and outline**: show one part of a note on its own, or jump around with an outline
  of its chapters and headings.
- **Study mode**: hide highlighted words and fill them in to test yourself.
- **Workshop**, a screen for studying:
  - **Flashcards** made from the rows of your notes, with review dates that adapt to how well you
    remember, drills, and Reschedule for a heavy week or an exam. New in 1.4: the Card box lists
    every card and the day it comes back, and lets you move, pause or restart cards.
  - **Concept maps**: lay out rows from your notes on a board and join them up.
  - **Graph sketcher**: draw graphs from equations, with sliders, and put them in a note. New in
    1.4: shade the area under a curve, and draw a line of best fit or a normal curve.
- **Version history**: every save keeps a version you can read or restore, and undo goes back
  past a save.
- **Maths**: subscripts and superscripts (H₂O, x²) from the PDF or typed, a symbol picker for
  Greek letters, maths symbols and arrows, formulas in a maths font, and typed equations written
  in LaTeX and drawn on their own row. Equations that plain text cannot hold import as a picture
  from the page, with their text as a searchable caption.
- **Blank notes**: write a note from scratch, with no file.
- **Exports Markdown** with the pictures in an images folder, or **a PDF** that looks like the
  note, with its colours, highlights, tables and equations.
- **Backups**: back up now or on a schedule, and restore from a backup.
- **Bookmarks and tags** for notebooks: keep some first, and filter the list.
- **Your look**: eight colour styles, each light and dark, with an accent colour; themes imported
  from VS Code, base16 and more; panel tints and a colour for each notebook card; notebook covers
  and wallpapers, which can rotate; the font of your notes, and one of its own for each
  notebook and for Chinese, Japanese, Arabic and other languages (new in 1.4); short animations; a
  notemate, an animated picture that keeps you company; and keys you can change. Settings has a
  search bar to find any setting.
- **Getting started**: a sandbox notebook that shows every feature, which you can copy to your
  own notebooks.

| Review an import | Read | Edit |
|---|---|---|
| ![The review screen](docs/screenshots/review.png) | ![The reader](docs/screenshots/reader.png) | ![Edit mode](docs/screenshots/edit-mode.png) |

## Install

Download the installer for your computer from the
[Releases page](https://github.com/Insomniac0816/NotesHelper/releases):

| Computer | File |
|----------|------|
| Windows 10 or 11 (64-bit) | `NotesHelper-1.4.0-windows-x64-setup.exe` |
| Mac with Apple silicon (M1 or later), macOS 14 Sonoma or later | `NotesHelper-1.4.0-macos-arm64.dmg` (experimental, untested on a Mac) |
| Mac with an Intel processor, macOS 14 Sonoma or later | `NotesHelper-1.4.0-macos-x86_64.dmg` (experimental, untested on a Mac) |

The app needs about 200 MB of disk space, plus room for your notes.

### Windows

1. Run `NotesHelper-1.4.0-windows-x64-setup.exe`.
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

### macOS (experimental, untested on a Mac)

The macOS version is built automatically on GitHub's Mac servers, but nobody has opened it on a
real Mac yet. It is on a separate **pre-release** on the Releases page, named "experimental,
untested on a Mac", not on the main 1.4.0 release. It may not start, and the macOS shortcuts
(⌘ keys) are not checked yet. If you try it, please tell us how it went (see
[Reporting problems](#reporting-problems)). Back up your notebooks first.

There is one `.dmg` file for Macs with Apple silicon (`arm64`) and one for Intel Macs
(`x86_64`). Not sure which Mac you have? Apple menu > **About This Mac**: "Chip: Apple M…"
means Apple silicon, "Processor: Intel…" means Intel.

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
   choose **+ New notebook** (Ctrl+N; ⌘N on a Mac) and give it a name.
2. **Import a lecture.** Open the notebook and drop a PDF, PowerPoint (.pptx) or Word (.docx)
   file on the box there, or choose a file: the import starts at once. In a notebook that has
   notes, drop the file anywhere on it, or choose **+ > Import file…** and pick the file, then
   choose **Import**. The new note goes into the open notebook. Drop or pick several files to
   import them at once: each becomes its own note. A big PDF takes a moment; you can cancel at
   any time. A scanned PDF (pictures of pages, with no text you can select) takes longer, as its
   text is read from the pictures, so check it against the original. This works for printed
   English, Simplified Chinese and Traditional Chinese, written left to right. A note from
   PowerPoint or Word has no Split view: **⋮ > Open original** opens the file in its own program.
3. **Check it.** The new note opens, and a message above it says how many items the import left
   out (watermarks, headers, page numbers, the contents page). If something is missing, press
   Ctrl+Shift+R and draw a box around it on the original PDF. After several files, a summary says
   what was imported: **Open first note** opens the first one. To check each import before it is
   saved, turn on **Settings > Import > Review before saving**: the review screen shows the new
   tree, the original page and what was left out, in groups by reason, with **Restore** on each
   item and **Restore all** on each group.
4. **Read and search.** The sidebar lists the notebook's notes. Fold sections with their arrows. Type
   in the search bar to highlight every match, then press Enter for the next match and
   Shift+Enter for the one before. A row's page tag shows its original page; Ctrl+\\ steps
   through Notes only, Split and PDF only.
5. **Edit.** The import is a best guess, so expect to fix a few rows. Press **Edit** (Ctrl+E)
   and click any text to type. Select rows (click, Shift+click,
   Ctrl+click) and use the edit bar: Indent, Outdent, Move under…, text size and colour,
   Delete. Drag a row by its handle to move it. Ctrl+Z undoes; the editing guide (F1 while
   editing) lists every action. A draft is kept as you type, in case the app or the computer
   stops.
6. **Save.** **Done** (Ctrl+S) saves your changes and leaves edit mode. So does leaving the
   note any other way, such as opening another note or closing the app. Changed your mind? Press
   **Edit** again and undo (Ctrl+Z) goes back past the save, or restore an older version in
   **⋮ > Version history**.
7. **Export.** In the sidebar, open the **⋮** menu beside the note's name and choose
   **Export…**. Choose Markdown or PDF, pick a name and folder and choose **Export**.
   Markdown gives a `.md` file and an images folder beside it, with no colours or text sizes.
   PDF gives one file that looks like the note on light paper. Keep working in the app: the
   export is a copy.
8. **Study.** Press Ctrl+Shift+D on a row to make it a flashcard: the row is the question and
   the rows under it are the answer. Review your cards in the **Workshop**, below Notebooks on
   the left. The Card box, concept maps and the graph sketcher are there too.
9. **Back up.** Open **Settings** (the gear on the left, or Ctrl+,) **> Storage**. **Back
   up…** saves your whole library (notebooks, original files, pictures and settings) as one `.zip`
   file. Under **Automatic backups**, choose Daily or Weekly and a folder. **Restore…**
   replaces your library with a backup and restarts the app.

On a Mac, use ⌘ wherever this README says Ctrl.

## Keyboard shortcuts

| Keys (Windows) | Keys (macOS) | What they do |
|----------------|--------------|--------------|
| Ctrl+N | ⌘N | New notebook (on the Notebooks screen) |
| Ctrl+Shift+F | ⇧⌘F | Search every note |
| Enter / Shift+Enter | Return / Shift+Return | Next / previous search match |
| Ctrl+E | ⌘E | Edit the note; again to save and stop |
| Ctrl+S | ⌘S | Save changes and leave edit mode |
| Ctrl+Z | ⌘Z | Undo |
| Ctrl+Shift+Z or Ctrl+Y | ⇧⌘Z | Redo |
| Ctrl+Shift+1 to 4 | ⌃⇧1 to 4 | Change the selected rows to a chapter, heading, block or line (in edit mode) |
| Ctrl+Shift+M | ⇧⌘M | Move under… (choose a new parent for the selected rows) |
| Ctrl+Shift+↑ / ↓ | ⇧⌘↑ / ↓ | Move the selected rows up or down |
| Ctrl+\\ | ⌘\\ | Notes only, Split or PDF only |
| Ctrl+Shift+L | ⇧⌘L | In Split: the note and the PDF scroll together, or stop |
| Ctrl+Shift+R | ⇧⌘R | Crop part of a PDF page into the note |
| Alt+→ / Alt+← | ⌥⌘→ / ⌥⌘← | Focus on the selected part / step back out |
| Ctrl+Shift+O | ⇧⌘O | Show or hide the outline |
| F11 | ⌃⌘F | Full screen, for a note or the graph sketcher |
| Ctrl+B, Ctrl+I | ⌘B, ⌘I | Bold, italic (in edit mode) |
| Ctrl+Shift+H | ⇧⌘H | Highlight, also while reading |
| Ctrl+K | ⌘K | Link to a heading in any note (while typing) |
| Ctrl+Enter | ⌘Return | Follow a link |
| Ctrl+= / Ctrl+Shift+= | ⌘= / ⇧⌘= | Subscript / superscript (in edit mode) |
| Ctrl+Shift+G | ⇧⌘G | Symbol picker: Greek letters, maths symbols, arrows (in edit mode) |
| Ctrl+Shift+Q | ⇧⌘Q | Typed equation in LaTeX, on its own row (in edit mode) |
| Ctrl+Shift+D | ⇧⌘D | Make the row a flashcard, or stop it being one |
| Ctrl+PgUp / PgDn | ⌘PgUp / PgDn | Previous / next note |
| Ctrl+, | ⌘, | Open Settings; again to go back |
| F1 | F1 | Help; in edit mode, the editing guide |

Every shortcut is listed in **Help > Keyboard shortcuts**, and you can change them in
**Settings > Shortcuts**.

## Not in version 1.4

- **Vertical text and handwriting in scanned PDFs**: vertical text (as in some Japanese and
  Taiwanese books) is not read, and handwriting is unreliable.
- **Older PowerPoint and Word files** (`.ppt` and `.doc`): save them as `.pptx` or `.docx` first.
- **Some charts and pictures in PowerPoint and Word files**: charts other than simple bar, line
  and pie charts, and EMF and WMF pictures, cannot be drawn by the app. They are
  listed as left out; **⋮ > Open original** shows them.
- **Sync between computers**: move your library with Back up and Restore instead.
- **A tested macOS version**: the macOS build is experimental until it has been tried on a
  real Mac.
- The import is not always right: every lecture is laid out differently. Check the note
  against the original page (Split helps) and fix it in edit mode.

## Privacy and your data

Notes Helper makes no network calls: no accounts, no sync, no updates check and no telemetry.
Your notes never leave your computer unless you export or back them up somewhere yourself.

Everything the app keeps (the database with your notebooks and notes, a copy of each imported
file, pictures and settings) is in one data folder:

| System | Data folder |
|--------|-------------|
| Windows | `%APPDATA%\Notes Helper` (usually `C:\Users\<you>\AppData\Roaming\Notes Helper`) |
| macOS | `~/Library/Application Support/Notes Helper` |

**Settings > Storage > Open folder** opens it. Markdown exports go to the folder you choose
(your Documents folder at first). Backups go where you save them; automatic backups go to the
folder you choose in Settings, which keeps the most recent ones and deletes older automatic
backups there. Uninstalling the app does not delete the data folder.

If something unexpected goes wrong, the app writes the details to `errors.log` in the data
folder: the time, the app's version and where in the code it happened. If the app closes by
itself, the details are added the next time it starts. The file stays small, is never sent and
is not part of a backup.

## Reporting problems

Found a bug or want a feature? In the app, open Settings > About and press
**Report a problem or request a feature**: it opens the
[GitHub Issues page](https://github.com/Insomniac0816/NotesHelper/issues) in your browser.
Say what you did, what you expected, and the version shown in About. Don't attach notebooks
or lecture files that are private. If the app said "Something went wrong", `errors.log` in the
data folder helps to find the cause. It can hold file names, so look through it before you
share it. The app sends nothing on its own.

## Licence

Notes Helper is released under the [MIT License](LICENSE).

The app bundles open-source libraries, among them Qt and PySide6 (LGPL 3.0), PDFium with
pypdfium2 (BSD and Apache 2.0) and ONNX Runtime (MIT). See
[THIRD-PARTY-NOTICES.md](installers/THIRD-PARTY-NOTICES.md) for the full list. The licence texts are installed with the app, in the `licenses` folder of
the install folder on Windows and in `Notes Helper.app/Contents/Resources/licenses` on macOS.

### Thanks

Rescheduling flashcards and the Card box's graph are inspired by
[WordVault](https://aerolith.org/wordvault), by César Del Solar. The review dates come from
[FSRS](https://github.com/open-spaced-repetition), by Open Spaced Repetition.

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
| `src/notes_helper/importer/` | Import pipeline for PDF, PPTX and DOCX: extraction, clean-up, layout (no Qt) |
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
