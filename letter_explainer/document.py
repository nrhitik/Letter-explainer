"""The data the rest of the tool works with: pages, words and where they are."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

# Look-alike characters that PDFs and OCR produce, mapped to the plain character
# a reader (and a search) expects. E.g. many PDFs store "-" as a soft hyphen.
_LOOKALIKES = str.maketrans(
    {
        "­": "-",  # soft hyphen
        "‐": "-",  # hyphen
        "‑": "-",  # non-breaking hyphen
        "ꞏ": "·",  # Latin letter sinological dot
        "∙": "·",  # bullet operator
    }
)


def clean_word_text(text: str) -> str:
    """Normalise one word's text: Unicode compatibility forms ("ﬁ" -> "fi",
    non-breaking space -> space) and look-alike characters, then trim."""
    return unicodedata.normalize("NFKC", text).translate(_LOOKALIKES).strip()


@dataclass(frozen=True)
class Word:
    text: str
    page: int  # 0-based page number within the letter
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in pixels of the page image
    line: tuple[int, int, int]  # (block, paragraph, line): words on the same line share it
    confidence: float  # OCR confidence 0-100; 100 for text read straight from a PDF


@dataclass
class Page:
    index: int
    image: np.ndarray  # colour (BGR) image that the word boxes refer to
    words: list[Word]
    source: Literal["pdf_text", "ocr"]
    notes: dict = field(default_factory=dict)  # what cleanup did, e.g. {"rotation": 90}


@dataclass
class Document:
    """All pages of one letter, plus the letter as one piece of text."""

    pages: list[Page]
    text: str = field(init=False)
    spans: list[tuple[int, int, Word]] = field(init=False)  # where each word sits in `text`

    def __post_init__(self) -> None:
        self.text, self.spans = build_text(self.pages)

    def words_in_range(self, start: int, end: int) -> list[Word]:
        """The words that overlap characters start..end of `text`."""
        return [word for s, e, word in self.spans if s < end and e > start]


def build_text(pages: list[Page]) -> tuple[str, list[tuple[int, int, Word]]]:
    """Join all words into one text and remember each word's character position.

    Words on the same line are joined with a space, lines with a line break,
    and new blocks or pages with a blank line. The positions let us map any
    piece of the text (such as a quote from the LLM) back to boxes on the page.
    """
    parts: list[str] = []
    spans: list[tuple[int, int, Word]] = []
    length = 0

    def add(piece: str) -> None:
        nonlocal length
        parts.append(piece)
        length += len(piece)

    for page_number, page in enumerate(pages):
        if page_number and page.words and parts:
            add("\n\n")
        previous: tuple[int, int, int] | None = None
        for word in page.words:
            if previous is not None:
                if word.line[0] != previous[0]:
                    add("\n\n")  # new block
                elif word.line != previous:
                    add("\n")  # new line or paragraph
                else:
                    add(" ")
            start = length
            add(word.text)
            spans.append((start, length, word))
            previous = word.line

    return "".join(parts), spans
