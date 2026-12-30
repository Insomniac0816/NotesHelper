# Tasks
v1.0.0 (sections 0-5), v1.1.0 (section 6), v1.2.0 (section 7) and v1.3.0 (section 8) are done and
released; their task lists are in Git history.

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


## 9. Version 1.4 (from LATER.md, the cleanup audit v3 and the UI review v2)
- [x] 9.1 Data safety and error messages.
- [x] 9.20 Find and fix the macOS crash.
- [x] 9.2 Faster start and Flashcards page.
- [x] 9.3 Small windows and visual fixes.
- [x] 9.4 Words broken at ligatures.
- [x] 9.5 Credit-line watermarks imported as lines.
- [x] 9.6 Home cards that say more.
- [x] 9.7 Fonts per language.
- [x] 9.8 Font per notebook.
- [x] 9.9 Links between notes and backlinks.
- [x] 9.10 Long notes open faster.
- [x] 9.26 Full screen for reading and the graph sketcher.
- [x] 9.12 Card box.
- [x] 9.21 Charts in notes.
- [x] 9.23 Shade the area under a graph.
- [x] 9.24 Line of best fit and normal curve.
- [x] 9.25 Geometry diagrams.
- [x] 9.27 Edit keeps the reading place, and graph LaTeX that compiles.
- [x] 9.28 Highlight while reading.
- [x] 9.13 Group left-out items by reason.
- [x] 9.14 Notemate follow-up.
- [x] 9.15 Import accuracy and speed.
- [x] 9.22 Import charts from PowerPoint and Word.
- [x] 9.16 One scale for corners and text.
- [x] 9.29 Import as a pop-up.
- [x] 9.17 Final clean-up and smoothness.
- [x] 9.30 A calmer look, less like a template.
- [ ] 9.18 v1.4 Settings, guide and changelog.
- [ ] 9.19 Release 1.4.0.

## Later
See `LATER.md` (grouped by priority).
