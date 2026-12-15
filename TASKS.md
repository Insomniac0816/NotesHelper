# Tasks

## 0. Setup and risk check
- [x] 0.1 Set up the uv project, PySide6 window, ruff, mypy and pytest. *Check: app opens, tests run.*
- [x] 0.2 Collect 5-10 real lecture PDFs (slide exports, Word exports, watermarked, two-column) in `fixtures/`.
- [x] 0.3 Extraction spike: dump text, font size, position and images with pypdfium2.
      *Check: headings are distinguishable on most fixtures. If not, revisit the library before building UI.*
- [x] 0.4 UI spike: one card block with inline editing and drag to reorder in Qt.
      *Check: it looks close to the mockup.*

## 1. Core data
- [x] 1.1 SQLite schema and migrations for notebooks, notes, nodes.
- [x] 1.2 Tree operations: insert, move, indent, outdent, delete, drop. *Check: tests cover cycles and subtrees.*
- [x] 1.3 Undo / redo command stack.

## 2. PDF import
- [x] 2.1 Extract lines and images with page positions.
- [x] 2.2 Remove watermarks, headers, footers, page numbers. *Check: none left in fixtures, no body text lost.*
- [x] 2.3 Build hierarchy from font size, numbering, bullets and indentation.
- [x] 2.4 Merge headings repeated across slides ("Memory", "Memory (cont.)").
- [x] 2.5 Import screen: pick or drop file, progress, errors.
- [x] 2.6 Review screen: original page beside the tree, restore removed items, confirm.

## 3. Library and reader
- [x] 3.1 Notebooks grid: create, rename, cover, duplicate, delete, search, filter.
- [x] 3.2 Reader with collapsible sidebar (note titles only).
- [x] 3.3 In-note search with next / previous.

## 4. Editor
- [x] 4.1 Edit mode: inline text editing, Save, Cancel, autosave.
- [x] 4.2 Toolbar: block type, size, colour, indent, outdent, insert, delete.
- [x] 4.3 Multi-select (Shift and Ctrl/Cmd click).
- [x] 4.4 "Move under..." to link selected nodes to a parent.
- [x] 4.5 Drag to reorder and re-parent, with a drop indicator.
- [x] 4.6 Blank notes: write a note from scratch, with no PDF.
      *Check: a saved blank note survives a restart; Cancel on an untouched one leaves nothing.*

## 5. Finish v1
- [x] 5.1 Markdown export with images folder.
- [x] 5.2 Settings: appearance, reading layout, editor, import and export defaults, storage, shortcuts.
- [x] 5.3 Help: empty states, tooltips, getting started notebook, editing guide, one-time tips.
- [x] 5.4 Backup and restore, with automatic backups.
- [x] 5.5 Test with a 200-page PDF; use model/view widgets or lazy loading if slow.
- [x] 5.6 Installers for macOS and Windows.
- [ ] 5.7 README for users: install, quick start, screenshots, licence.
- [x] 5.8 Original PDF in the app: beside the note (Split) or across the reader (PDF only),
      plus "Open in PDF viewer". *Check: every page can be reached, in reading and edit mode.*
- [x] 5.9 Edit mode polish: the focus stays in the note after toolbar actions, the edit bar stands
      out from the note, and the edit button shows a checkmark while editing.
- [x] 5.10 Hardening from docs/edge-cases.md: database busy timeout, one running copy,
      delete unused pictures. *Check: two launches give one window; unused pictures go at startup.*
- [x] 5.11 Leave Settings back to where you were: the rail icon again, Ctrl/Cmd+, , Esc or the
      close button. *Check: a note comes back at the same place; a deleted notebook leads to Notebooks.*

## Later (not v1)
See `LATER.md` (grouped by priority).
