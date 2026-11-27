"""Turn a letter (photos or a PDF) into a Document: page images plus words with positions."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

from . import ocr, preprocess
from .document import Document, Page
from .loading import load_letter
from .preprocess import ALL_STEPS


def prepare_for_ocr(image: np.ndarray, steps: frozenset[str] = ALL_STEPS) -> tuple[np.ndarray, np.ndarray, dict]:
    """Run the chosen cleanup steps on one page photo.

    Returns (colour image for display, grey image for OCR, notes on what was done).
    Both images always have the same shape, so word boxes from OCR fit the colour one.
    """
    notes: dict = {}
    if "flatten" in steps:
        corners = preprocess.find_page_corners(image)
        notes["page_outline_found"] = corners is not None
        if corners is not None:
            image = preprocess.flatten_page(image, corners)
    if "upscale" in steps:
        image, factor = preprocess.ensure_resolution(image)
        notes["upscaled_by"] = round(factor, 2)

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    if "shadows" in steps:
        gray = preprocess.remove_shadows(gray)

    if "orientation" in steps:
        rotation, confidence = ocr.detect_rotation(gray)
        notes["rotation"] = rotation
        notes["rotation_confidence"] = confidence
        if rotation:
            image = preprocess.rotate_quarter(image, rotation)
            gray = preprocess.rotate_quarter(gray, rotation)

    if "deskew" in steps:
        angle = preprocess.estimate_skew(gray)
        notes["skew_degrees"] = angle
        if abs(angle) >= 0.2:
            image = preprocess.rotate_by(image, angle)
            gray = preprocess.rotate_by(gray, angle)

    return image, gray, notes


def read_letter(paths: Sequence[Path], steps: frozenset[str] = ALL_STEPS) -> Document:
    """Read all pages of one letter. PDF text is used directly; everything else goes through OCR."""
    pages = []
    for raw in load_letter(paths):
        if raw.words is not None:
            pages.append(Page(raw.index, raw.image, raw.words, "pdf_text", {"origin": raw.origin}))
            continue
        image, gray, notes = prepare_for_ocr(raw.image, steps)
        notes["origin"] = raw.origin
        pages.append(Page(raw.index, image, ocr.ocr_words(gray, raw.index), "ocr", notes))
    return Document(pages)
