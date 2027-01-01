# Tasks
v1.0.0 (sections 0-5), v1.1.0 (section 6), v1.2.0 (section 7), v1.3.0 (section 8) and v1.4.0 (section 9)
are done and released; their task lists are in Git history.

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


## 10. Version 1.4.1 (from LATER.md)
- [x] 10.1 Split the four largest classes.
- [x] 10.2 A bin for deleted notes and notebooks.
- [x] 10.3 Inequalities in the graph sketcher.
- [x] 10.4 More statistics in the graph sketcher.
- [ ] 10.5 More geometry: constructions and measures.
- [ ] 10.8 Radians and degrees in the graph sketcher.
- [ ] 10.9 Complex plane in the graph sketcher.
- [ ] 10.6 v1.4.1 Settings, guide and changelog.
- [ ] 10.7 Release 1.4.1.

## Later
See `LATER.md` (grouped by priority).
