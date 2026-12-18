# Tasks
v1.0.0 (sections 0-5) and v1.1.0 (section 6) are done and released; their task lists are in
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


## 7. Version 1.2 (high priority from LATER.md)
- [x] 7.1 Optimisation from CLEANUP.md.
- [x] 7.18 Responsive edits and closing Settings.
- [x] 7.2 Equation fixtures and sub/superscripts.
- [x] 7.21 Open long notes faster.
- [ ] 7.20 Type subscripts and superscripts.
- [x] 7.3 Display equations and equation pictures.
- [x] 7.4 Settings and theme out of Qt.
- [x] 7.5 Home wallpaper rotation.
- [x] 7.6 Theme presets.
- [x] 7.7 Appearance shortcut on Home.
- [x] 7.8 Interface animations.
- [x] 7.9 Pop-ups, panel colours and guide banner.
- [x] 7.19 Import themes.
- [x] 7.10 Copy Getting started to my notebooks.
- [ ] 7.11 Multi-file import.
- [ ] 7.12 Pin notebook.
- [ ] 7.16 Notebook tags and filter.
- [ ] 7.17 Link to PDF page.
- [ ] 7.13 PDF export.
- [ ] 7.14 v1.2 Settings, guide and changelog.
- [ ] 7.15 Release 1.2.0.

## Later
See `LATER.md` (grouped by priority).
