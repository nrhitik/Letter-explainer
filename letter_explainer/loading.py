"""Read a letter from image files or a PDF into page images (plus words, if the PDF has real text)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageOps

from .config import RENDER_DPI
from .document import Word, clean_word_text

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
PDF_SUFFIX = ".pdf"
MIN_PDF_WORDS = 20  # a PDF page with fewer words than this is treated as a scan


@dataclass
class RawPage:
    index: int  # 0-based page number within the letter
    image: np.ndarray  # colour (BGR)
    words: list[Word] | None  # words from the PDF's text, or None if the page needs OCR
    origin: str  # which file (and page) it came from


def letter_files(folder: Path) -> list[Path]:
    """The page files in a letter folder, sorted by name. That order is the page order."""
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES | {PDF_SUFFIX})


def load_letter(paths: Sequence[Path]) -> list[RawPage]:
    """Load one letter from its files (images, one per page, and/or PDFs), in page order."""
    pages: list[RawPage] = []
    for path in map(Path, paths):
        suffix = path.suffix.lower()
        if suffix == PDF_SUFFIX:
            pages.extend(_load_pdf(path, first_index=len(pages)))
        elif suffix in IMAGE_SUFFIXES:
            pages.append(RawPage(len(pages), load_image(path), None, path.name))
        else:
            raise ValueError(f"Unsupported file type: {path.name}")
    return pages


def load_image(path: Path) -> np.ndarray:
    """Open a photo upright, the way the phone showed it, as a BGR array for OpenCV.

    Phones often store photos sideways plus a note ("EXIF orientation") saying how
    to turn them. Pillow applies that note; OpenCV's imread would also choke on
    folder names with umlauts on Windows, which Pillow handles fine.
    """
    with Image.open(path) as image:
        upright = ImageOps.exif_transpose(image).convert("RGB")
        return cv2.cvtColor(np.asarray(upright), cv2.COLOR_RGB2BGR)


def _load_pdf(path: Path, first_index: int) -> list[RawPage]:
    pages: list[RawPage] = []
    scale = RENDER_DPI / 72  # PDF coordinates are in points (1/72 inch)
    with pymupdf.open(path) as pdf:
        for number, page in enumerate(pdf):
            index = first_index + number
            pixmap = page.get_pixmap(dpi=RENDER_DPI)
            image = np.frombuffer(pixmap.samples, np.uint8).reshape(pixmap.height, pixmap.width, pixmap.n)
            image = cv2.cvtColor(image, cv2.COLOR_RGBA2BGR if pixmap.n == 4 else cv2.COLOR_RGB2BGR)

            words = _pdf_words(page, index, scale)
            pages.append(RawPage(index, image, words if len(words) >= MIN_PDF_WORDS else None, f"{path.name} p{number + 1}"))
    return pages


def _pdf_words(page: pymupdf.Page, index: int, scale: float) -> list[Word]:
    """Words from the PDF's own text, with boxes in the pixels of the rendered page image."""
    words = []
    for x0, y0, x1, y1, raw_text, block, line, _ in page.get_text("words", sort=True):
        text = clean_word_text(raw_text)
        if not text:
            continue
        rect = pymupdf.Rect(x0, y0, x1, y1) * page.rotation_matrix  # handles rotated PDF pages
        box = (int(rect.x0 * scale), int(rect.y0 * scale), int(rect.x1 * scale), int(rect.y1 * scale))
        words.append(Word(text, index, box, (block, 0, line), 100.0))
    return words
