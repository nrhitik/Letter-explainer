"""Made-up letter images for development, tests and README screenshots.

Typesets the made-up sample letters (samples/*.txt) on A4 pages, then imitates
what phones and scanners do to real letters: tilt, shadows, a photo of the page
lying on a table, sideways pages, low resolution and JPEG compression.
No real letter is involved, so everything this produces is safe to share.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageDraw, ImageFont

from .preprocess import rotate_by

DPI = 300
A4_MM = (210, 297)
A4_POINTS = (595, 842)
FONT_SIZE_PT = 11
LINE_SPACING = 1.35
MARGINS_MM = {"left": 25, "right": 20, "top": 20}
FONT_CANDIDATES = [
    Path(r"C:\Windows\Fonts\arial.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]


def font_file() -> Path | None:
    """A TrueType font with umlauts and €, if this computer has one."""
    return next((p for p in FONT_CANDIDATES if p.exists()), None)


def mm_to_px(mm: float, dpi: int = DPI) -> int:
    return round(mm / 25.4 * dpi)


def wrap(text: str, fits: Callable[[str], bool]) -> list[str]:
    """Greedy word wrap: fits(line) says whether a line is short enough."""
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if current and not fits(candidate):
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def render_letter(text: str, dpi: int = DPI) -> np.ndarray:
    """Typeset a letter on a white A4 page. Returns a colour (BGR) image."""
    width, height = mm_to_px(A4_MM[0], dpi), mm_to_px(A4_MM[1], dpi)
    page = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(page)
    size = round(FONT_SIZE_PT / 72 * dpi)
    path = font_file()
    font = ImageFont.truetype(str(path), size) if path else ImageFont.load_default(size)
    left, right, top = (mm_to_px(MARGINS_MM[k], dpi) for k in ("left", "right", "top"))
    line_height = round(size * LINE_SPACING)

    y = top
    for paragraph in text.splitlines():
        for line in wrap(paragraph, lambda s: draw.textlength(s, font=font) <= width - left - right) or [""]:
            if y + line_height > height - top:
                raise ValueError("letter text does not fit on one page")
            draw.text((left, y), line, fill="black", font=font)
            y += line_height
    return cv2.cvtColor(np.asarray(page), cv2.COLOR_RGB2BGR)


# --- what phones and scanners do to a page --------------------------------------


def _smooth_field(shape: tuple[int, int], make_small: Callable[[int, int], np.ndarray]) -> np.ndarray:
    """Build a smooth float mask on a small grid, then scale it up (much faster)."""
    height, width = shape
    small = make_small(max(height // 8, 1), max(width // 8, 1)).astype(np.float32)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_LINEAR)


def add_shadow(image: np.ndarray, strength: float = 0.5) -> np.ndarray:
    """Darken the page toward one corner and add a soft blob, like a hand's or phone's shadow."""

    def mask(h: int, w: int) -> np.ndarray:
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        gradient = 1.0 - strength * 0.6 * (xx / w + yy / h) / 2
        blob = np.zeros((h, w), np.float32)
        cv2.ellipse(blob, (int(w * 0.75), int(h * 0.7)), (int(w * 0.35), int(h * 0.2)), 30, 0, 360, 1.0, -1)
        blob = cv2.GaussianBlur(blob, (0, 0), sigmaX=w * 0.08)
        return gradient * (1.0 - strength * blob)

    shade = _smooth_field(image.shape[:2], mask)
    return np.clip(image.astype(np.float32) * shade[..., None], 0, 255).astype(np.uint8)


def photograph(image: np.ndarray, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Imitate a phone photo (3024x4032) of the page lying on a brown table.

    Returns (photo, the page's four corners in the photo), so tests can check
    that the cleanup finds the page where it really is.
    """
    rng = np.random.default_rng(seed)
    canvas_w, canvas_h = 3024, 4032

    texture = _smooth_field((canvas_h, canvas_w), lambda h, w: cv2.GaussianBlur(rng.normal(0, 1, (h, w)), (0, 0), 6))
    table = np.array([70, 95, 125], np.float32) + texture[..., None] * 25  # BGR brown

    # The page fills about 84% of the photo's height and keeps A4 proportions;
    # moving each corner a little then adds perspective and a slight rotation.
    page_h = canvas_h * 0.84
    page_w = page_h * A4_MM[0] / A4_MM[1]
    left, top = (canvas_w - page_w) / 2, (canvas_h - page_h) / 2
    corners = np.array(
        [[left, top], [left + page_w, top], [left + page_w, top + page_h], [left, top + page_h]], np.float32
    )
    corners += (rng.uniform(-0.03, 0.03, corners.shape) * [canvas_w, canvas_h]).astype(np.float32)

    h, w = image.shape[:2]
    source = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], np.float32)
    matrix = cv2.getPerspectiveTransform(source, corners)
    page = cv2.warpPerspective(image, matrix, (canvas_w, canvas_h), flags=cv2.INTER_LINEAR).astype(np.float32)
    paper = cv2.warpPerspective(np.full((h, w), 255, np.uint8), matrix, (canvas_w, canvas_h))
    paper = cv2.GaussianBlur(paper, (5, 5), 0).astype(np.float32)[..., None] / 255
    photo = page * paper + table * (1 - paper)

    def vignette(hh: int, ww: int) -> np.ndarray:  # darker toward the edges, like a phone camera
        yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
        distance = ((xx / ww - 0.5) ** 2 + (yy / hh - 0.5) ** 2) / 0.5
        return 1.0 - 0.25 * distance

    photo *= _smooth_field((canvas_h, canvas_w), vignette)[..., None]
    photo = cv2.GaussianBlur(photo, (0, 0), 1.0)
    photo += rng.standard_normal(photo.shape, dtype=np.float32) * 3  # sensor noise
    return np.clip(photo, 0, 255).astype(np.uint8), corners


def jpeg_roundtrip(image: np.ndarray, quality: int) -> np.ndarray:
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return cv2.imdecode(buffer, cv2.IMREAD_COLOR)


def low_quality(image: np.ndarray) -> np.ndarray:
    """Half the resolution (about 150 DPI) and heavy JPEG compression."""
    small = cv2.resize(image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    return jpeg_roundtrip(small, quality=50)


VARIANTS: dict[str, Callable[[np.ndarray, int], np.ndarray]] = {
    "clean": lambda img, seed: img,
    "tilt": lambda img, seed: rotate_by(img, 3.5),
    "shadow": lambda img, seed: add_shadow(img),
    "photo": lambda img, seed: photograph(img, seed)[0],
    "photo_shadow": lambda img, seed: photograph(add_shadow(img), seed)[0],
    "sideways": lambda img, seed: cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE),
    "low_quality": lambda img, seed: low_quality(img),
}


def save_jpg(image: np.ndarray, path: Path, quality: int = 90) -> None:
    """Save as JPEG. Works with any characters in the path, unlike cv2.imwrite on Windows."""
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG encoding failed")
    Path(path).write_bytes(buffer.tobytes())


# --- PDFs ----------------------------------------------------------------------


def scanned_pdf(image: np.ndarray, path: Path) -> None:
    """A PDF that holds only a picture of the page, like a scanner app makes."""
    ok, buffer = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=A4_POINTS[0], height=A4_POINTS[1])
        page.insert_image(page.rect, stream=buffer.tobytes())
        pdf.save(path)


def digital_pdf(text: str, path: Path) -> None:
    """A PDF with real, selectable text, like a letter downloaded from online banking."""
    fontfile = font_file()
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=A4_POINTS[0], height=A4_POINTS[1])
        if fontfile:
            page.insert_font(fontname="body", fontfile=str(fontfile))
            font, fontname = pymupdf.Font(fontfile=str(fontfile)), "body"
        else:  # built-in Helvetica: fine for umlauts, but has no € sign
            font, fontname = pymupdf.Font("helv"), "helv"

        points = lambda mm: mm / 25.4 * 72  # noqa: E731
        left, right = points(MARGINS_MM["left"]), points(MARGINS_MM["right"])
        max_width = A4_POINTS[0] - left - right
        y = points(MARGINS_MM["top"]) + FONT_SIZE_PT
        for paragraph in text.splitlines():
            for line in wrap(paragraph, lambda s: font.text_length(s, fontsize=FONT_SIZE_PT) <= max_width) or [""]:
                if line:
                    page.insert_text((left, y), line, fontname=fontname, fontsize=FONT_SIZE_PT)
                y += FONT_SIZE_PT * LINE_SPACING
        pdf.save(path)
