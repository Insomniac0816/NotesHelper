# Tasks
v1.0.0 (sections 0-5), v1.1.0 (section 6) and v1.2.0 (section 7) are done and released; their task lists are in
Git history.

## Rules
- Every version ends with one wrap-up task, the last of its feature tasks, depending on all
  of them. It documents the version: a changelog entry under Settings > About, the
  Settings for what the version added (preferences, shortcuts), and the Getting started
  guide for each new feature, including work done outside a task.
- A fix made outside a task gets a line, with its commit, under "Fixes made outside a task"
  in the version's wrap-up task file, so the changelog can list it.
- When a task is added to a version later, the wrap-up task keeps its number and gains the
  new task in its "Depends on", so it still cannot be started before the new task is done.
- After the wrap-up task comes one release task, always the last in its section, depending on
  the wrap-up task. It ships the version: the version number, the README, the installer,
  the clean-machine test, the tag and the release. The next version starts a new section.


## 8. Version 1.3 (from LATER.md)
- [x] 8.1 Cleanup v2.
- [x] 8.2 PDF pane crop tool.
- [ ] 8.3 Quick type switch (Ctrl+Shift+1 to 4).
- [ ] 8.4 OCR for scanned PDFs.
- [ ] 8.5 PPTX and DOCX import.
- [ ] 8.6 Live linked scrolling in Split.
- [x] 8.7 Workshop screen.
- [ ] 8.8 Flashcards with spaced repetition (FSRS).
- [ ] 8.9 Postpone for flashcards.
- [x] 8.10 Graph sketcher.
- [ ] 8.11 Concept map.
- [ ] 8.12 Table optimisation.
- [ ] 8.13 Callouts.
- [x] 8.14 Pin notebook.
- [x] 8.15 Notebook tags and filter.
- [x] 8.16 Link to PDF page.
- [x] 8.17 Layering test for db.
- [x] 8.20 Notemate (animated picture overlay).
- [x] 8.21 Notemate states and idle variants.
- [x] 8.22 Notemate reactions.
- [x] 8.23 Search all notes.
- [x] 8.24 Import ends on the new note.
- [ ] 8.25 Ask before leaving a changed review.
- [ ] 8.26 Group left-out items by reason.
- [ ] 8.27 Reader header: fewer buttons, fits narrow windows.
- [ ] 8.28 Small UI fixes.
- [ ] 8.29 Save on leaving, no Cancel.
- [ ] 8.30 Edit bar: one row in every view.
- [x] 8.31 Citrus and Grimoire styles.
- [ ] 8.32 Import only from inside a notebook.
- [x] 8.33 Faster style switch with an ink blot.
- [ ] 8.18 v1.3 Settings, guide and changelog.
- [ ] 8.19 Release 1.3.0.

## Later
See `LATER.md` (grouped by priority).
