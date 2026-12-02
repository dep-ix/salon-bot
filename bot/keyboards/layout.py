"""Button sizes that fit a narrow phone screen without «...» at the end of a label.

Widths are counted in "letters": an emoji is about two letters wide. The limits are for
a narrow phone screen (360 points: most Android phones and small iPhones) with Telegram's
default font size.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence

ZERO_WIDTH_JOINER = "\u200d"
EMOJI_WIDTH = 2
# How many letters fit into one button when a row has this many buttons.
MAX_WIDTH_BY_COLUMNS = {1: 36, 2: 17, 3: 11, 4: 7, 5: 5}
# Short words a shortened label must not end with.
DANGLING_WORDS = frozenset({"и", "с", "со", "в", "во", "на", "для", "по", "от", "до"})


def label_width(label: str) -> int:
    width = 0
    joined = False  # the part of an emoji after a zero width joiner adds no width
    for char in label:
        category = unicodedata.category(char)
        if char == ZERO_WIDTH_JOINER:
            joined = True
        elif category in ("Mn", "Me", "Cf"):  # variation selectors and other marks
            continue
        elif category == "So":
            width += 0 if joined else EMOJI_WIDTH
            joined = False
        else:
            width += 1
            joined = False
    return width


def fits(label: str, columns: int) -> bool:
    limit = MAX_WIDTH_BY_COLUMNS.get(columns, min(MAX_WIDTH_BY_COLUMNS.values()))
    return label_width(label) <= limit


def fit_words(prefix: str, tail: str, columns: int = 1) -> str:
    """`prefix` + as many whole words of `tail` as fit, never ending on «и», «с», «на»...

    «Вт 08.12, 12:00, Коррекция и окрашивание бровей» becomes «Вт 08.12, 12:00, Коррекция».
    """
    words = tail.split()
    while words:
        label = prefix + " ".join(words)
        if fits(label, columns) and words[-1].lower() not in DANGLING_WORDS:
            return label
        words.pop()
    return prefix.rstrip(", ")


def columns_for(labels: Sequence[str], wanted: int) -> int:
    """`wanted` columns if every label fits into them, otherwise fewer (at least one)."""
    for columns in range(wanted, 1, -1):
        if all(fits(label, columns) for label in labels):
            return columns
    return 1
