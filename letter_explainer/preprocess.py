"""Clean up page photos before OCR.

The cleanup steps, each of which can be switched off to measure what it adds:
  flatten      find the sheet of paper in a photo and warp it into a flat rectangle
  upscale      enlarge small images (Tesseract reads best at about 300 DPI)
  shadows      even out the lighting so shadows and dark corners disappear
  orientation  turn sideways or upside-down pages upright (uses Tesseract, see reading.py)
  deskew       straighten slightly tilted text lines
"""

from __future__ import annotations

import cv2
import numpy as np

ALL_STEPS = frozenset({"flatten", "upscale", "shadows", "orientation", "deskew"})

MIN_WIDTH = 1700  # pages narrower than this (in pixels) are enlarged...
TARGET_WIDTH = 2480  # ...to this width: A4 at 300 DPI


# --- flatten -------------------------------------------------------------------


def order_corners(points: np.ndarray) -> np.ndarray:
    """Sort four points as top-left, top-right, bottom-right, bottom-left."""
    pts = np.asarray(points, np.float32).reshape(4, 2)
    total = pts.sum(axis=1)  # x + y: smallest at top-left, largest at bottom-right
    diff = np.diff(pts, axis=1).ravel()  # y - x: smallest at top-right, largest at bottom-left
    return np.array([pts[np.argmin(total)], pts[np.argmin(diff)], pts[np.argmax(total)], pts[np.argmax(diff)]], np.float32)


def find_page_corners(image: np.ndarray) -> np.ndarray | None:
    """Find the four corners of the sheet of paper in a photo.

    Returns the corners (top-left, top-right, bottom-right, bottom-left) in pixels,
    or None if there is no clear page outline, for example because the image is
    already cropped to the page.
    """
    return detect_page(image)[0]


def detect_page(image: np.ndarray) -> tuple[np.ndarray | None, str | None]:
    """Like find_page_corners, but also says which method found the page."""
    height, width = image.shape[:2]
    scale = min(1.0, 1000 / max(height, width))  # work on a small copy: faster, less noise
    small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else image
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
    small_area = gray.shape[0] * gray.shape[1]

    # Two ways to see the page:
    #  edges      its outline (edge thresholds adapt to the photo's overall brightness)
    #  colourless paper is white or grey even in shadow, while most tables have colour
    # A third way, "bright paper on a darker table" (Otsu threshold on brightness),
    # was removed: on the real letters it found a bright area inside the letter
    # instead of the page on 11 of 12 pages, and cropping to it ruined the OCR.
    median = float(np.median(gray))
    edges = cv2.Canny(gray, int(max(0, 0.67 * median)), int(min(255, 1.33 * median)))
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    saturation = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[..., 1], (5, 5), 0)
    _, colourless = cv2.threshold(saturation, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    for method, outline in (("edges", edges), ("colourless", colourless)):
        contours, _ = cv2.findContours(outline, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
            if cv2.contourArea(contour) < 0.25 * small_area:
                break  # too small to be the page; the rest are smaller still
            approx = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
            if len(approx) != 4 or not cv2.isContourConvex(approx):
                continue
            corners = order_corners(approx.reshape(4, 2) / scale)
            if _covers_whole_image(corners, width, height) or not _plausible_page(corners):
                return None, None
            return corners, method
    return None, None


def _covers_whole_image(corners: np.ndarray, width: int, height: int, tolerance: float = 0.03) -> bool:
    frame = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
    return bool(np.all(np.abs(corners - frame) <= tolerance * max(width, height)))


def _side_lengths(corners: np.ndarray) -> tuple[float, float]:
    tl, tr, br, bl = corners
    width = max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl))
    height = max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr))
    return float(width), float(height)


def _plausible_page(corners: np.ndarray) -> bool:
    width, height = _side_lengths(corners)
    return height > 0 and 0.5 <= width / height <= 2.0


A4_RATIO = 210 / 297  # width / height of an A4 page in portrait


def flatten_page(image: np.ndarray, corners: np.ndarray) -> np.ndarray:
    """Warp the photographed page into a flat, straight rectangle.

    Perspective makes a photographed page look narrower or wider than it is.
    German letters are almost always A4, so a page that is roughly A4-shaped
    (within 15%) is warped to exact A4 proportions, keeping its longer side.
    """
    width, height = _side_lengths(corners)
    portrait = height >= width
    ratio = width / height if portrait else height / width
    if abs(ratio / A4_RATIO - 1) <= 0.15:
        if portrait:
            width = height * A4_RATIO
        else:
            height = width * A4_RATIO
    width, height = int(round(width)), int(round(height))
    target = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], np.float32)
    matrix = cv2.getPerspectiveTransform(corners.astype(np.float32), target)
    return cv2.warpPerspective(image, matrix, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


# --- upscale -------------------------------------------------------------------


def ensure_resolution(image: np.ndarray) -> tuple[np.ndarray, float]:
    """Enlarge narrow pages to A4 width at 300 DPI. Returns (image, factor used)."""
    width = image.shape[1]
    if width >= MIN_WIDTH:
        return image, 1.0
    factor = TARGET_WIDTH / width
    return cv2.resize(image, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC), factor


# --- shadows -------------------------------------------------------------------


def remove_shadows(gray: np.ndarray) -> np.ndarray:
    """Even out the lighting by dividing the page by an estimate of its blank paper.

    Text strokes are thin, so "dilating" a small copy of the page (each pixel takes
    the brightest value around it) wipes the text out and leaves only the paper's
    brightness, shadows included. Dividing by that makes the paper evenly white
    while the text stays dark.
    """
    height, width = gray.shape
    small = cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    paper = cv2.dilate(small, np.ones((7, 7), np.uint8))
    paper = cv2.medianBlur(paper, 21)
    paper = cv2.resize(paper, (width, height), interpolation=cv2.INTER_LINEAR)
    return cv2.divide(gray, paper, scale=255)


# --- rotation ------------------------------------------------------------------


def rotate_quarter(image: np.ndarray, clockwise_degrees: int) -> np.ndarray:
    """Rotate by 90, 180 or 270 degrees clockwise (0 = unchanged)."""
    turns = {0: None, 90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
    code = turns[clockwise_degrees % 360]
    return image if code is None else cv2.rotate(image, code)


def rotate_by(image: np.ndarray, degrees: float, background: int = 255, interpolation: int = cv2.INTER_CUBIC) -> np.ndarray:
    """Rotate counter-clockwise by any angle, enlarging the canvas so no corner is cut off."""
    height, width = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), degrees, 1.0)
    cos, sin = abs(matrix[0, 0]), abs(matrix[0, 1])
    new_width, new_height = int(height * sin + width * cos), int(height * cos + width * sin)
    matrix[0, 2] += new_width / 2 - width / 2
    matrix[1, 2] += new_height / 2 - height / 2
    return cv2.warpAffine(image, matrix, (new_width, new_height), flags=interpolation, borderValue=(background,) * 3)


# --- deskew --------------------------------------------------------------------


def estimate_skew(gray: np.ndarray, max_angle: float = 5.0) -> float:
    """The small rotation (degrees, counter-clockwise) that makes the text lines level.

    Idea: when lines are level, each row of pixels is either full of ink (a text
    line) or empty (the gap between lines), so the ink-per-row values vary a lot.
    When tilted, every row catches a bit of several lines and the values even out.
    So try angles and keep the one with the biggest variation: first in 0.5 degree
    steps, then in 0.1 degree steps around the best one.
    """
    scale = min(1.0, 1000 / gray.shape[1])
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    _, ink = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    height, width = ink.shape
    center = (width / 2, height / 2)

    def variation(angle: float) -> float:
        matrix = cv2.getRotationMatrix2D(center, float(angle), 1.0)
        rotated = cv2.warpAffine(ink, matrix, (width, height), flags=cv2.INTER_NEAREST, borderValue=0)
        return float(np.var(rotated.sum(axis=1, dtype=np.float64)))

    coarse = max(np.arange(-max_angle, max_angle + 0.01, 0.5), key=variation)
    fine = max(np.arange(coarse - 0.5, coarse + 0.51, 0.1), key=variation)
    return round(float(fine), 2)
