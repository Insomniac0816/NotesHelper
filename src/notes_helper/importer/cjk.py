"""Chinese text, which is written without spaces between words. Must not import Qt."""

from __future__ import annotations

from typing import Final

_WIDE_MARKS: Final = frozenset("，。；：！？（）「」『』、《》〈〉【】…")  # noqa: RUF001


def is_cjk(char: str) -> bool:
    """True for a Chinese character or its punctuation, which is as wide as it is tall."""
    return "\u3400" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff" or char in _WIDE_MARKS


def has_cjk(text: str) -> bool:
    return any(is_cjk(char) for char in text)
