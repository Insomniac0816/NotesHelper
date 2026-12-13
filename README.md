# Notes Helper

An offline desktop notebook app for students. Import a lecture PDF and get a clean, editable
tree of notes (chapters, headings, blocks, lines and images) that you can then export as Markdown.

**Status: early development, not usable yet.** The PDF extraction and clean-up steps, the note
tree and undo work and have tests. The app's screens are still to come. See
[TASKS.md](TASKS.md) for progress.

Nothing goes over the network: no accounts, sync or telemetry.

## What it does (planned for v1)

- Removes watermarks, headers, footers, page numbers and tables of contents from the PDF.
  Every removed item is flagged so you can restore it.
- Builds a hierarchy from font size, numbering, bullets and indentation.
- Lets you review the original page beside the tree before you confirm the import.
- Has a reader with a chapter sidebar and search.
- Has an editor with indent and outdent, Move under..., drag to reorder, text size and colour,
  undo, autosave, and Save or Cancel.
- Exports Markdown with an images folder, and does backups.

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

### Layout

| Path | What is there |
|------|---------------|
| `src/notes_helper/core/` | Node model, tree operations, undo history (no Qt) |
| `src/notes_helper/importer/` | PDF pipeline: extraction, clean-up, layout (no Qt) |
| `src/notes_helper/db/` | SQLite storage and numbered migrations |
| `src/notes_helper/ui/` | Qt widgets: library, reader, editor, settings, theme |
| `fixtures/` | Sample PDFs used by the tests, kept locally only (see below) |
| `docs/design/` | UI mockups, the reference for how screens look |
| `tasks/` | One file per task in `TASKS.md`, with its "Done when" checks |
| `tools/` | Developer scripts (progress report, PDF dump) |

The node tree in SQLite is the source of truth. Markdown is only an export format, because it
can't hold colour, size or stable node ids.

### Fixtures

The sample lecture PDFs and their expected output are not in git, because lecture material is
usually copyrighted. Keep your own copies in `fixtures/`. Tests that need a missing PDF are
skipped. [fixtures/README.md](fixtures/README.md) lists the kinds of PDF needed, and
`fixtures/expected/SCHEMA.md` describes the expected-output format.

### Contributing

Work through `TASKS.md` one task at a time. A task is ticked only when its check passes and the
"Done when" boxes in its `tasks/T<n>-*.md` file are ticked too (`tests/test_progress.py`
checks this). Ask before adding a dependency. GPL and AGPL runtime libraries, including
PyMuPDF, are not used.
