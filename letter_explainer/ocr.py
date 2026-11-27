"""Tesseract OCR: which way up a page is, and every word with its box."""

from __future__ import annotations

import re
from functools import cache

import numpy as np
import pytesseract

from .config import OCR_LANGUAGE, find_tesseract
from .document import Word, clean_word_text

MIN_ROTATION_CONFIDENCE = 1.5  # below this, Tesseract is guessing: leave the page as it is


@cache
def _setup() -> None:
    pytesseract.pytesseract.tesseract_cmd = find_tesseract()


def detect_rotation(gray: np.ndarray) -> tuple[int, float]:
    """How far to turn the page clockwise (0, 90, 180 or 270) to make it upright.

    Uses Tesseract's orientation detection ("OSD"). Returns (degrees, confidence);
    degrees is 0 when there is too little text or Tesseract is unsure.
    """
    _setup()
    try:
        osd = pytesseract.image_to_osd(gray, config="--psm 0")
    except pytesseract.TesseractError:
        return 0, 0.0  # e.g. "too few characters"
    rotate = re.search(r"Rotate: (\d+)", osd)
    confidence = re.search(r"Orientation confidence: ([\d.]+)", osd)
    degrees = int(rotate.group(1)) if rotate else 0
    score = float(confidence.group(1)) if confidence else 0.0
    return (degrees if score >= MIN_ROTATION_CONFIDENCE else 0), score


def ocr_words(gray: np.ndarray, page: int, psm: int = 3) -> list[Word]:
    """Read every word on the page with its box, line and confidence.

    psm 3 lets Tesseract find the layout itself (address window, info block,
    body text), which suits letters. --oem 1 uses its neural-network engine.
    """
    _setup()
    data = pytesseract.image_to_data(
        gray, lang=OCR_LANGUAGE, config=f"--oem 1 --psm {psm}", output_type=pytesseract.Output.DICT
    )
    words = []
    for i, raw_text in enumerate(data["text"]):
        text = clean_word_text(raw_text)
        confidence = float(data["conf"][i])
        if not text or confidence < 0:  # empty entries are layout markers (block, line, ...)
            continue
        x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        line = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        words.append(Word(text, page, (x, y, x + w, y + h), line, confidence))
    return words
