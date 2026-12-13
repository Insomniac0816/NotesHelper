import re
from dataclasses import replace

import pytest

from notes_helper.ui.theme import DARK, build_qss
from notes_helper.ui.theme import qss as qss_module

HEX = re.compile(r"#[0-9a-fA-F]{6}\b")


def test_dark_qss_fills_every_placeholder() -> None:
    qss = build_qss(DARK)
    assert "$" not in qss
    assert DARK.window_bg in qss
    assert DARK.accent in qss


def test_qss_template_has_no_hard_coded_colours() -> None:
    # Colours must come from tokens so Light / System themes work.
    assert HEX.findall(qss_module._QSS_TEMPLATE.template) == []


def test_every_colour_in_qss_is_a_token() -> None:
    used = set(HEX.findall(build_qss(DARK)))
    assert used <= set(DARK.colours().values())


def test_changing_a_token_changes_the_qss() -> None:
    light_bg = replace(DARK, name="test", window_bg="#fafafa")
    assert "#fafafa" in build_qss(light_bg)


@pytest.mark.parametrize("bad", ["red", "#fff", "#12345g", "13171b"])
def test_tokens_reject_non_hex_colours(bad: str) -> None:
    with pytest.raises(ValueError, match="window_bg"):
        replace(DARK, window_bg=bad)


def test_colours_excludes_name() -> None:
    assert "name" not in DARK.colours()
