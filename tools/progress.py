"""Show project progress from TASKS.md and the task files in tasks/.

Reads the checklist in TASKS.md and each tasks/T<n>-*.md file (its "Depends on" line and its
"Done when" boxes), then prints progress per section, the tasks that are ready to start, and
any mismatch between the two, such as a task ticked in TASKS.md whose "Done when" boxes are
not ticked.

Usage::

    uv run python tools/progress.py          # report
    uv run python tools/progress.py --check  # exit 1 if anything is inconsistent

``tests/test_progress.py`` runs the same check, so ``uv run pytest`` fails on a mismatch.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SECTION_RE = re.compile(r"^## (\d+)\. (.+?)\s*$")
ITEM_RE = re.compile(r"^- \[([ xX])\] (\d+\.\d+) (.+?)\s*$")
BOX_RE = re.compile(r"^- \[([ xX])\] ")
TITLE_RE = re.compile(r"^# Task (\d+\.\d+): (.+?)\s*$")
DEPENDS_RE = re.compile(r"^\*\*Depends on:\*\*\s*(.*?)\s*$")


@dataclass
class Task:
    number: str
    title: str
    section: str
    done: bool
    file: Path | None = None
    depends: list[str] = field(default_factory=list)
    done_when: list[bool] = field(default_factory=list)  # one entry per "Done when" box

    @property
    def sort_key(self) -> tuple[int, int]:
        major, minor = self.number.split(".")
        return int(major), int(minor)


@dataclass
class Report:
    sections: list[tuple[str, list[Task]]]
    problems: list[str]
    root: Path = ROOT

    @property
    def tasks(self) -> list[Task]:
        return [t for _, ts in self.sections for t in ts]

    def ready(self) -> list[Task]:
        """Unfinished tasks whose dependencies are all done, in TASKS.md order."""
        done = {t.number for t in self.tasks if t.done}
        return [t for t in self.tasks if not t.done and all(d in done for d in t.depends)]


def parse_tasks_md(text: str) -> list[tuple[str, list[Task]]]:
    sections: list[tuple[str, list[Task]]] = []
    for line in text.splitlines():
        if m := SECTION_RE.match(line):
            sections.append((f"{m[1]}. {m[2]}", []))
        elif (m := ITEM_RE.match(line)) and sections:
            title = m[3].split("*Check:")[0].strip().rstrip(".")
            name = sections[-1][0]
            sections[-1][1].append(Task(m[2], title, name, done=m[1] != " "))
    return sections


def parse_task_file(text: str) -> tuple[str, str, list[str], list[bool]]:
    """Return number, title, dependencies and the state of each "Done when" box."""
    number = title = ""
    depends: list[str] = []
    boxes: list[bool] = []
    in_done_when = False
    for line in text.splitlines():
        if m := TITLE_RE.match(line):
            number, title = m[1], m[2]
        elif m := DEPENDS_RE.match(line):
            depends = re.findall(r"\d+\.\d+", m[1])
        elif line.startswith("## "):
            in_done_when = line.strip() == "## Done when"
        elif in_done_when and (m := BOX_RE.match(line)):
            boxes.append(m[1] != " ")
    return number, title, depends, boxes


def build_report(root: Path = ROOT) -> Report:
    problems: list[str] = []
    sections = parse_tasks_md((root / "TASKS.md").read_text(encoding="utf-8"))
    by_number = {t.number: t for _, ts in sections for t in ts}

    for path in sorted((root / "tasks").glob("T*.md")):
        number, _title, depends, boxes = parse_task_file(path.read_text(encoding="utf-8"))
        rel = path.relative_to(root).as_posix()
        if not number:
            problems.append(f"{rel}: no '# Task <n>: <title>' line")
            continue
        task = by_number.get(number)
        if task is None:
            problems.append(f"{rel}: task {number} is not listed in TASKS.md")
            continue
        task.file, task.depends, task.done_when = path, depends, boxes

    for task in by_number.values():
        label = f"Task {task.number}"
        if task.file is None:
            problems.append(f"{label}: no file tasks/T{task.number}-*.md")
            continue
        if not task.done_when:
            problems.append(f"{label}: no '## Done when' boxes in its task file")
        for dep in task.depends:
            if dep not in by_number:
                problems.append(f"{label}: depends on unknown task {dep}")
            elif task.done and not by_number[dep].done:
                problems.append(f"{label} is ticked but its dependency {dep} is not")
        if task.done and not all(task.done_when):
            missing = task.done_when.count(False)
            problems.append(
                f"{label} is ticked in TASKS.md but {missing} 'Done when' box(es) in "
                f"{task.file.name} are not"
            )
        if not task.done and task.done_when and all(task.done_when):
            problems.append(
                f"{label}: every 'Done when' box is ticked but TASKS.md does not tick it"
            )
    return Report(sections, problems, root)


def _bar(done: int, total: int, width: int = 20) -> str:
    filled = round(width * done / total) if total else 0
    return "[" + "#" * filled + "." * (width - filled) + "]"


def format_report(report: Report) -> str:
    tasks = report.tasks
    done = sum(t.done for t in tasks)
    pct = round(100 * done / len(tasks)) if tasks else 0
    out = [f"Notes Helper v1: {done}/{len(tasks)} tasks done {_bar(done, len(tasks))} {pct}%", ""]
    width = max((len(name) for name, _ in report.sections), default=0)
    for name, ts in report.sections:
        d = sum(t.done for t in ts)
        out.append(f"  {name:<{width}}  {d}/{len(ts)}  {_bar(d, len(ts), 10)}")

    ready = report.ready()
    out.append("")
    if ready:
        nxt = ready[0]
        where = f"  ({nxt.file.relative_to(report.root).as_posix()})" if nxt.file else ""
        out.append(f"Next:  {nxt.number} {nxt.title}{where}")
        if len(ready) > 1:
            out.append("Also ready: " + ", ".join(f"{t.number} {t.title}" for t in ready[1:]))
    elif done == len(tasks):
        out.append("All v1 tasks are done.")
    else:
        out.append("No task is ready: every unfinished task waits on another.")

    out.append("")
    if report.problems:
        out.append(f"Problems ({len(report.problems)}):")
        out.extend(f"  - {p}" for p in report.problems)
    else:
        out.append("TASKS.md and tasks/ agree.")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Show progress from TASKS.md and tasks/.")
    ap.add_argument("--check", action="store_true", help="exit 1 if there are problems")
    args = ap.parse_args(argv)
    report = build_report()
    print(format_report(report))
    return 1 if args.check and report.problems else 0


if __name__ == "__main__":
    sys.exit(main())
