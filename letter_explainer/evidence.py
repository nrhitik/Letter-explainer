"""Find each quote from the LLM in the letter and mark it on the page.

This is what lets the user check every fact: if the quote is found, we can
highlight the exact sentence it came from. If it is not found, the fact is
shown as unverified.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from rapidfuzz import fuzz

from .document import Document, Word

MIN_SCORE = 90  # how similar (0-100) a passage must be to count as a close match

# Characters that look different but mean the same, mapped to one form before comparing.
_SAME = str.maketrans(
    {"„": '"', "“": '"', "”": '"', "«": '"', "»": '"', "‚": "'", "‘": "'", "’": "'", "–": "-", "—": "-", "·": "-"}
)


@dataclass
class QuoteMatch:
    start: int  # character range in document.text
    end: int
    score: float  # 100 = found exactly
    words: list[Word]

    @property
    def status(self) -> str:
        return "exact" if self.score >= 100 else "close"


def _normalize(text: str) -> tuple[str, list[int]]:
    """Lower-case, unify look-alike characters and collapse whitespace.

    Also returns, for each character of the result, its position in the
    original text, so a match can be mapped back. (lower() keeps German
    text the same length, unlike casefold(), which turns "ß" into "ss".)
    """
    chars: list[str] = []
    positions: list[int] = []
    for position, char in enumerate(text.translate(_SAME).lower()):
        if char.isspace():
            if not chars or chars[-1] == " ":
                continue
            char = " "
        chars.append(char)
        positions.append(position)
    while chars and chars[-1] == " ":
        chars.pop()
        positions.pop()
    return "".join(chars), positions


class QuoteFinder:
    """Locates quotes in one document. Normalises the document text once."""

    def __init__(self, document: Document) -> None:
        self.document = document
        self._text, self._positions = _normalize(document.text)

    def locate(self, quote: str, min_score: float = MIN_SCORE) -> QuoteMatch | None:
        wanted, _ = _normalize(quote)
        if len(wanted) < 3 or len(wanted) > len(self._text):
            return None

        found = self._text.find(wanted)
        if found >= 0:
            start, end, score = found, found + len(wanted), 100.0
        else:
            # Best-matching passage of the same length, e.g. when the model fixed an OCR typo.
            alignment = fuzz.partial_ratio_alignment(wanted, self._text)
            if alignment is None or alignment.score < min_score:
                return None
            start, end, score = alignment.dest_start, alignment.dest_end, round(alignment.score, 1)

        original_start = self._positions[start]
        original_end = self._positions[end - 1] + 1
        return QuoteMatch(original_start, original_end, score, self.document.words_in_range(original_start, original_end))


def line_boxes(words: list[Word]) -> list[tuple[int, tuple[int, int, int, int]]]:
    """Merge the boxes of words on the same line: one box per line, as (page, box)."""
    merged: dict[tuple[int, tuple[int, int, int]], list[int]] = {}
    for word in words:
        key = (word.page, word.line)
        x0, y0, x1, y1 = word.box
        if key not in merged:
            merged[key] = [x0, y0, x1, y1]
        else:
            box = merged[key]
            box[0], box[1], box[2], box[3] = min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1)
    return [(page, tuple(box)) for (page, _), box in merged.items()]


def draw_highlights(
    image: np.ndarray,
    boxes: list[tuple[int, int, int, int]],
    color: tuple[int, int, int] = (0, 200, 255),
    alpha: float = 0.35,
    pad: int = 4,
) -> np.ndarray:
    """A copy of the page with see-through coloured boxes (BGR colour) and outlines."""
    overlay = image.copy()
    for x0, y0, x1, y1 in boxes:
        cv2.rectangle(overlay, (x0 - pad, y0 - pad), (x1 + pad, y1 + pad), color, -1)
    result = cv2.addWeighted(overlay, alpha, image, 1 - alpha, 0)
    for x0, y0, x1, y1 in boxes:
        cv2.rectangle(result, (x0 - pad, y0 - pad), (x1 + pad, y1 + pad), color, 2)
    return result
