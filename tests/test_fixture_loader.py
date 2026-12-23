import json
from pathlib import Path

import pytest

from fixture_loader import (
    FIXTURES_DIR,
    FixtureError,
    FixtureMissingError,
    fixture_names,
    load_expected,
    load_fixture,
    parse_expected,
    require_fixture,
    summary,
)

LINE = {"type": "line", "content": "Some text", "source_page": 1}


def _write(root: Path, name: str, data: object, *, pdf: bool = True) -> None:
    (root / "expected").mkdir(parents=True, exist_ok=True)
    (root / "expected" / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
    if pdf:
        (root / f"{name}.pdf").write_bytes(b"%PDF-1.7\n")


# --- The committed files -------------------------------------------------------------


def test_worked_example_parses() -> None:
    expected = load_expected(FIXTURES_DIR / "expected" / "_example.json")

    assert expected.is_written
    assert expected.pages == (1, 2)
    assert [n.type for n in expected.all_nodes()] == [
        "chapter", "block", "line", "line", "block", "line", "line", "line", "image",
    ]  # fmt: skip
    assert {item.reason for item in expected.removed or ()} == {
        "watermark",
        "page_number",
        "repeated_image",
    }


def test_sibling_lists_give_each_parents_children_in_order() -> None:
    expected = load_expected(FIXTURES_DIR / "expected" / "_example.json")

    assert [[n.content for n in siblings] for siblings in expected.sibling_lists()] == [
        ["Memory"],
        ["Location", "Capacity"],
        [
            "Short-term memory relies on the prefrontal cortex",
            "Long-term memories are consolidated by the hippocampus",
        ],
        [
            "About 7 ± 2 items (Miller, 1956)",
            "Chunking increases what we can hold",
            "Diagram of the multi-store model",
        ],
        ["e.g. phone numbers in groups of 3-4"],
    ]


@pytest.mark.parametrize("name", ["_example", "_example-handout"])
def test_examples_parse_and_are_not_listed_as_fixtures(name: str) -> None:
    expected = load_expected(FIXTURES_DIR / "expected" / f"{name}.json")

    assert expected.is_written
    assert name not in fixture_names()


def test_every_committed_expected_file_is_valid() -> None:
    # Runs without the PDFs, so mistakes in hand-written files show up on any machine.
    errors = []
    for name in fixture_names():
        try:
            load_expected(FIXTURES_DIR / "expected" / f"{name}.json")
        except FixtureError as exc:
            errors.append(str(exc))
    assert errors == []


# --- Loading ---------------------------------------------------------------------------


def test_load_fixture_returns_pdf_and_expected(tmp_path: Path) -> None:
    _write(tmp_path, "slides", {"categories": ["slide_export"], "nodes": [LINE], "removed": []})

    fixture = load_fixture("slides", tmp_path)

    assert fixture.name == "slides"
    assert fixture.pdf_path == tmp_path / "slides.pdf"
    assert fixture.expected.categories == ("slide_export",)
    assert fixture.expected.nodes is not None
    assert fixture.expected.nodes[0].content == "Some text"


def test_pdf_extension_is_matched_case_insensitively(tmp_path: Path) -> None:
    _write(tmp_path, "slides", {"categories": ["slide_export"]}, pdf=False)
    (tmp_path / "slides.PDF").write_bytes(b"%PDF-1.7\n")

    assert load_fixture("slides", tmp_path).pdf_path.name == "slides.PDF"


def test_missing_pdf_raises(tmp_path: Path) -> None:
    _write(tmp_path, "slides", {"categories": ["slide_export"]}, pdf=False)

    with pytest.raises(FixtureMissingError, match="not committed to git"):
        load_fixture("slides", tmp_path)


def test_require_fixture_skips_when_pdf_missing(tmp_path: Path) -> None:
    _write(tmp_path, "slides", {"categories": ["slide_export"]}, pdf=False)

    with pytest.raises(pytest.skip.Exception):
        require_fixture("slides", tmp_path)


def test_missing_expected_file_raises(tmp_path: Path) -> None:
    (tmp_path / "slides.pdf").write_bytes(b"%PDF-1.7\n")

    with pytest.raises(FixtureError, match=r"create fixtures/expected/slides\.json"):
        load_fixture("slides", tmp_path)


def test_invalid_json_reports_line(tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text('{"categories": ["slide_export",]}', encoding="utf-8")

    with pytest.raises(FixtureError, match=r"bad\.json: not valid JSON \(line 1"):
        load_expected(tmp_path / "bad.json")


def test_categories_only_file_is_valid_but_not_written() -> None:
    expected = parse_expected({"categories": ["word_export"]})

    assert not expected.is_written
    assert expected.nodes is None
    assert expected.removed is None


def test_scanned_pdf_with_a_tree_is_valid() -> None:
    """Its text is read by OCR (task 8.4), so it can have a tree like any other PDF."""
    expected = parse_expected({"categories": ["scanned"], "nodes": [LINE], "removed": []})
    assert expected.is_scanned and expected.nodes


def test_scanned_pdf_with_empty_output_is_valid() -> None:
    expected = parse_expected({"categories": ["scanned"], "nodes": [], "removed": []})

    assert expected.is_scanned
    assert expected.is_written


def test_equations_are_read_with_their_page_and_text() -> None:
    expected = parse_expected(
        {"categories": ["word_export"], "equations": [{"page": 28, "text": "lim f(x) = 0"}]}
    )

    assert [(e.page, e.text) for e in expected.equations] == [(28, "lim f(x) = 0")]
    assert parse_expected({"categories": ["word_export"]}).equations == ()


@pytest.mark.parametrize(
    ("equation", "message"),
    [
        ({"page": 0, "text": "x"}, r"equations\[0\]\.page"),
        ({"page": 2, "text": " "}, r"equations\[0\]\.text"),
        ({"page": 2}, r"missing 'text'"),
    ],
)
def test_equation_errors(equation: object, message: str) -> None:
    with pytest.raises(FixtureError, match=message):
        parse_expected({"categories": ["word_export"], "equations": [equation]})


def test_image_node_may_have_no_content() -> None:
    expected = parse_expected(
        {
            "categories": ["images"],
            "nodes": [{"type": "image", "source_page": 3}],
            "removed": [],
        }
    )

    assert expected.nodes is not None
    assert expected.nodes[0].content == ""


# --- Validation errors -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], r"expected an object"),
        ({}, r"missing 'categories'"),
        ({"categories": []}, r"at least one category"),
        ({"categories": ["slides"]}, r"'slides' is not one of"),
        ({"categories": ["scanned", "scanned"]}, r"listed twice"),
        ({"categories": ["images"], "nodez": []}, r"unknown key 'nodez'"),
        ({"categories": ["images"], "nodes": [LINE]}, r"'nodes' and 'removed' together"),
        ({"categories": ["images"], "removed": []}, r"'nodes' and 'removed' together"),
        ({"categories": ["images"], "nodes": [], "removed": []}, r"nodes is empty"),
        ({"categories": ["images"], "pages": []}, r"at least one page"),
        ({"categories": ["images"], "pages": [2, 1]}, r"increasing order"),
        ({"categories": ["images"], "pages": [0]}, r"page number \(1 or more\)"),
        ({"categories": ["images"], "notes": 3}, r"notes: expected a string"),
    ],
)
def test_top_level_errors(data: object, message: str) -> None:
    with pytest.raises(FixtureError, match=message):
        parse_expected(data)


@pytest.mark.parametrize(
    ("node", "message"),
    [
        ({"type": "paragraph", "content": "x", "source_page": 1}, r"nodes\[0\]\.type"),
        ({"type": "line", "source_page": 1}, r"content: required for a line node"),
        ({"type": "line", "content": "  ", "source_page": 1}, r"required for a line node"),
        ({"type": "line", "content": 5, "source_page": 1}, r"content: expected a string"),
        ({"type": "line", "content": "x"}, r"missing 'source_page'"),
        ({"type": "line", "content": "x", "source_page": True}, r"source_page"),
        ({"type": "line", "content": "x", "source_page": "1"}, r"source_page"),
        ({"type": "line", "content": "x", "source_page": 1, "children": {}}, r"children"),
        ({"type": "line", "content": "x", "source_page": 1, "page": 1}, r"unknown key 'page'"),
        (
            {"type": "block", "content": "x", "source_page": 1, "children": [{"type": "line"}]},
            r"nodes\[0\]\.children\[0\]: missing",
        ),
    ],
)
def test_node_errors(node: object, message: str) -> None:
    with pytest.raises(FixtureError, match=message):
        parse_expected({"categories": ["images"], "nodes": [node], "removed": []})


@pytest.mark.parametrize(
    ("item", "message"),
    [
        ({"content": "3", "page": 3, "reason": "noise"}, r"removed\[0\]\.reason"),
        ({"content": "", "page": 3, "reason": "footer"}, r"removed\[0\]\.content"),
        ({"page": 3, "reason": "footer"}, r"missing 'content'"),
    ],
)
def test_removed_item_errors(item: object, message: str) -> None:
    with pytest.raises(FixtureError, match=message):
        parse_expected({"categories": ["images"], "nodes": [LINE], "removed": [item]})


def test_removed_entry_with_several_pages_becomes_one_item_per_page() -> None:
    expected = parse_expected(
        {
            "categories": ["page_numbers"],
            "nodes": [LINE],
            "removed": [
                {"content": "Handout 3", "pages": [3, 4], "reason": "header"},
                {"content": "Page 3", "page": 3, "reason": "page_number"},
            ],
        }
    )

    assert [(item.content, item.page) for item in expected.removed or ()] == [
        ("Handout 3", 3),
        ("Handout 3", 4),
        ("Page 3", 3),
    ]


@pytest.mark.parametrize(
    ("item", "message"),
    [
        ({"content": "x", "reason": "header"}, r"give either 'page'"),
        ({"content": "x", "page": 1, "pages": [1], "reason": "header"}, r"give either 'page'"),
        ({"content": "x", "pages": [], "reason": "header"}, r"removed\[0\]\.pages"),
        ({"content": "x", "pages": [4, 3], "reason": "header"}, r"increasing order"),
        ({"content": "x", "pages": 3, "reason": "header"}, r"expected a list"),
    ],
)
def test_removed_page_errors(item: object, message: str) -> None:
    with pytest.raises(FixtureError, match=message):
        parse_expected({"categories": ["images"], "nodes": [LINE], "removed": [item]})


def test_table_of_contents_is_a_removal_reason() -> None:
    expected = parse_expected(
        {
            "categories": ["word_export"],
            "nodes": [LINE],
            "removed": [{"content": "Contents", "pages": [2, 3], "reason": "table_of_contents"}],
        }
    )

    assert [item.reason for item in expected.removed or ()] == ["table_of_contents"] * 2


def test_partial_flag() -> None:
    written = {"categories": ["images"], "nodes": [LINE], "removed": []}

    assert not parse_expected(written).partial
    assert parse_expected({**written, "partial": True}).partial
    with pytest.raises(FixtureError, match=r"partial: expected true or false"):
        parse_expected({**written, "partial": "yes"})


def test_nodes_and_removed_must_be_on_listed_pages() -> None:
    nested = {**LINE, "source_page": 1, "children": [{**LINE, "source_page": 4}]}
    with pytest.raises(FixtureError, match=r"on page 4, which is not listed"):
        parse_expected(
            {"categories": ["images"], "pages": [1, 2], "nodes": [nested], "removed": []}
        )

    footer = {"content": "Week 3", "page": 5, "reason": "footer"}
    with pytest.raises(FixtureError, match=r"on page 5, which is not listed"):
        parse_expected(
            {"categories": ["images"], "pages": [1], "nodes": [LINE], "removed": [footer]}
        )


# --- Progress report -------------------------------------------------------------------


def test_summary_on_empty_folder(tmp_path: Path) -> None:
    report = summary(tmp_path)

    assert "(none yet)" in report
    assert "PDFs: 0 (need 5 to 10)" in report
    assert "Hand-written trees: 0" in report


def test_summary_reports_progress_and_problems(tmp_path: Path) -> None:
    written = {"categories": ["slide_export"], "nodes": [LINE], "removed": []}
    for name in ["a", "b", "c"]:
        _write(tmp_path, name, written)
    _write(tmp_path, "d", {**written, "partial": True})
    _write(tmp_path, "scan", {"categories": ["scanned"], "nodes": [], "removed": []})
    _write(tmp_path, "broken", {"categories": ["nope"]})
    _write(tmp_path, "no-pdf", {"categories": ["two_column"]}, pdf=False)
    (tmp_path / "orphan.pdf").write_bytes(b"%PDF-1.7\n")

    report = summary(tmp_path)

    assert "PDFs: 7 (need 5 to 10)" in report
    assert "Hand-written trees: 4 (need 2, scanned excluded)" in report
    assert "NO EXPECTED FILE: create expected/orphan.json" in report
    assert "written, partial" in report
    assert "PDF MISSING" in report
    assert "INVALID" in report
    assert "broken.json: categories: 'nope' is not one of" in report
    # two_column only comes from a fixture whose PDF is missing, so it is not covered.
    assert "missing: word_export, watermarked, page_numbers, two_column, images" in report
    assert "NOT YET" not in report
