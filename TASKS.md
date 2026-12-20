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


## 8. Version 1.3 (high priority from LATER.md)
- [x] 8.1 Cleanup v2.
- [x] 8.2 PDF pane crop tool.
- [ ] 8.3 Quick type switch (Ctrl+Shift+1 to 4).
- [ ] 8.4 OCR for scanned PDFs.
- [ ] 8.5 PPTX and DOCX import.
- [ ] 8.6 Live linked scrolling in Split.
- [ ] 8.7 Fonts per language.
- [ ] 8.8 Font per notebook.
- [ ] 8.9 Cover initials for numbered names.
- [ ] 8.10 Credit-line watermarks imported as lines.
- [ ] 8.11 Links between notes and backlinks.
- [ ] 8.12 Notes side by side or in tabs.
- [ ] 8.13 Callouts.
- [x] 8.14 Pin notebook.
- [x] 8.15 Notebook tags and filter.
- [ ] 8.16 Link to PDF page.
- [x] 8.17 Layering test for db.
- [x] 8.20 Notemate (animated picture overlay).
- [x] 8.21 Notemate states and idle variants.
- [ ] 8.22 Notemate reactions.
- [ ] 8.23 Notemate per notebook.
- [ ] 8.18 v1.3 Settings, guide and changelog.
- [ ] 8.19 Release 1.3.0.

## Later
See `LATER.md` (grouped by priority).
