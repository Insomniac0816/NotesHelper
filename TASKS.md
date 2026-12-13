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
- [ ] 2.1 Extract lines and images with page positions.
- [ ] 2.2 Remove watermarks, headers, footers, page numbers. *Check: none left in fixtures, no body text lost.*
- [ ] 2.3 Build hierarchy from font size, numbering, bullets and indentation.
- [ ] 2.4 Merge headings repeated across slides ("Memory", "Memory (cont.)").
- [ ] 2.5 Import screen: pick or drop file, progress, errors.
- [ ] 2.6 Review screen: original page beside the tree, restore removed items, confirm.

## 3. Library and reader
- [ ] 3.1 Notebooks grid: create, rename, cover, duplicate, delete, search, filter.
- [ ] 3.2 Reader with collapsible chapter sidebar.
- [ ] 3.3 In-note search with next / previous.

## 4. Editor
- [ ] 4.1 Edit mode: inline text editing, Save, Cancel, autosave.
- [ ] 4.2 Toolbar: block type, size, colour, indent, outdent, insert, delete.
- [ ] 4.3 Multi-select (Shift and Ctrl/Cmd click).
- [ ] 4.4 "Move under..." to link selected nodes to a parent.
- [ ] 4.5 Drag to reorder and re-parent, with a drop indicator.

## 5. Finish v1
- [ ] 5.1 Markdown export with images folder.
- [ ] 5.2 Settings: theme, text size, sidebar, autosave, handles, delete confirmation.
- [ ] 5.3 Backup and restore.
- [ ] 5.4 Test with a 200-page PDF; use model/view widgets or lazy loading if slow.
- [ ] 5.5 Installers for macOS and Windows.

## Later (not v1)
OCR, PPTX/DOCX import, PDF export.
Flashcards (parent = question, children = answer; Ctrl/Cmd+Shift+F to flag a node).
Hoist into a branch with a breadcrumb bar (check it does not clash with Alt+Up/Down moves).
Inline formatting (bold, italic, code, formulas): needs a rich-text `content` format, which
affects search, Markdown export and typing undo.
`# ` at the start of a node turns it into a heading. No other Markdown triggers: there are no
list or quote types, and imported text really does start with `1.`.
