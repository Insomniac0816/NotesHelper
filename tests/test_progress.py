"""Tests for tools/progress.py, and the check that TASKS.md and tasks/ agree."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("progress", ROOT / "tools" / "progress.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["progress"] = module  # dataclasses look the module up while building
    spec.loader.exec_module(module)
    return module


progress = _load()

TASKS_MD = """# Tasks

## 0. Setup
- [x] 0.1 Set up the project. *Check: app opens.*
- [ ] 0.2 Collect PDFs.
      *Check: five or more.*

## 1. Core
- [ ] 1.1 Schema.

## Later (not v1)
OCR.
"""


def _task_file(number: str, title: str, depends: str, boxes: list[bool]) -> str:
    lines = "\n".join(f"- [{'x' if b else ' '}] item {i}" for i, b in enumerate(boxes))
    return (
        f"# Task {number}: {title}\n\n**Depends on:** {depends}\n\n## Goal\n- [ ] not a box\n\n"
        f"## Done when\n{lines}\n\n## Prompt to paste into Claude Code\n- [ ] not a box\n"
    )


def _repo(tmp_path: Path, tasks_md: str, files: dict[str, str]) -> Path:
    (tmp_path / "TASKS.md").write_text(tasks_md, encoding="utf-8")
    (tmp_path / "tasks").mkdir()
    for name, text in files.items():
        (tmp_path / "tasks" / name).write_text(text, encoding="utf-8")
    return tmp_path


def _good_files() -> dict[str, str]:
    return {
        "T0.1-setup.md": _task_file("0.1", "Setup", "-", [True, True]),
        "T0.2-pdfs.md": _task_file("0.2", "PDFs", "0.1", [False]),
        "T1.1-schema.md": _task_file("1.1", "Schema", "0.1, 0.2", [False, False]),
    }


def test_repository_tasks_agree() -> None:
    """TASKS.md and every tasks/*.md file must agree: tick both when a task is done."""
    report = progress.build_report(ROOT)
    assert report.problems == []


def test_parses_sections_titles_and_ticks() -> None:
    sections = progress.parse_tasks_md(TASKS_MD)
    assert [name for name, _ in sections] == ["0. Setup", "1. Core"]
    first = sections[0][1][0]
    assert (first.number, first.title, first.done) == ("0.1", "Set up the project", True)
    assert [t.done for _, ts in sections for t in ts] == [True, False, False]


def test_parses_task_file_only_done_when_boxes() -> None:
    number, title, depends, boxes = progress.parse_task_file(
        _task_file("1.1", "Schema", "0.1, 0.2", [True, False])
    )
    assert (number, title, depends, boxes) == ("1.1", "Schema", ["0.1", "0.2"], [True, False])


def test_consistent_repo_has_no_problems_and_next_task(tmp_path: Path) -> None:
    report = progress.build_report(_repo(tmp_path, TASKS_MD, _good_files()))
    assert report.problems == []
    assert [t.number for t in report.ready()] == ["0.2"]  # 1.1 waits on 0.2


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        (
            {"T0.1-setup.md": _task_file("0.1", "Setup", "-", [True, False])},
            "Task 0.1 is ticked in TASKS.md but 1 'Done when' box(es)",
        ),
        (
            {"T0.2-pdfs.md": _task_file("0.2", "PDFs", "0.1", [True])},
            "Task 0.2: every 'Done when' box is ticked but TASKS.md does not tick it",
        ),
        (
            {"T0.1-setup.md": _task_file("0.1", "Setup", "1.1", [True, True])},
            "Task 0.1 is ticked but its dependency 1.1 is not",
        ),
        (
            {"T1.1-schema.md": _task_file("1.1", "Schema", "9.9", [False])},
            "Task 1.1: depends on unknown task 9.9",
        ),
        ({"T7.1-extra.md": _task_file("7.1", "Extra", "-", [False])}, "not listed in TASKS.md"),
    ],
)
def test_reports_mismatches(tmp_path: Path, files: dict[str, str], expected: str) -> None:
    report = progress.build_report(_repo(tmp_path, TASKS_MD, _good_files() | files))
    assert any(expected in p for p in report.problems), report.problems


def test_reports_missing_task_file(tmp_path: Path) -> None:
    files = _good_files()
    del files["T1.1-schema.md"]
    report = progress.build_report(_repo(tmp_path, TASKS_MD, files))
    assert report.problems == ["Task 1.1: no file tasks/T1.1-*.md"]


def test_format_report(tmp_path: Path) -> None:
    text = progress.format_report(progress.build_report(_repo(tmp_path, TASKS_MD, _good_files())))
    assert "1/3 tasks done" in text
    assert "Next:  0.2 Collect PDFs" in text
    assert "TASKS.md and tasks/ agree." in text
