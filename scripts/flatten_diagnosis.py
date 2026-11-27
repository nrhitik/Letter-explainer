"""Numbers-only diagnosis of the "flatten" step on the real letters.

For every page: was a page outline found, by which method, how much of the
photo it covers, and the OCR confidence with and without flattening.
If flattening lowers the confidence a lot, it probably cropped to a box
inside the letter instead of the page. Prints numbers only, never text.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.flatten_diagnosis
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2

from letter_explainer import ocr
from letter_explainer.loading import letter_files, load_letter
from letter_explainer.preprocess import ALL_STEPS, detect_page
from letter_explainer.reading import prepare_for_ocr

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Letter"
UNCERTAIN = 60
FULL_FRAMES = {(3024, 4032), (4032, 3024)}  # uncropped phone photos


def ocr_stats(image, steps) -> tuple[float, float, int, dict]:
    _, gray, notes = prepare_for_ocr(image, steps)
    words = ocr.ocr_words(gray, 0)
    if not words:
        return 0.0, 1.0, 0, notes
    confidences = [w.confidence for w in words]
    return sum(confidences) / len(confidences), sum(c < UNCERTAIN for c in confidences) / len(confidences), len(words), notes


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    hurt, missed, rows = 0, 0, 0
    for folder in sorted(p for p in DATA.iterdir() if p.is_dir()):
        for raw in load_letter(letter_files(folder)):
            if raw.words is not None:
                continue
            height, width = raw.image.shape[:2]
            frame = "full-frame" if (width, height) in FULL_FRAMES else "cropped   "
            corners, method = detect_page(raw.image)
            covers = cv2.contourArea(corners.astype("float32")) / (width * height) if corners is not None else 0.0

            with_conf, with_unc, with_words, notes = ocr_stats(raw.image, ALL_STEPS)
            without_conf, without_unc, without_words, _ = ocr_stats(raw.image, ALL_STEPS - {"flatten"})
            rows += 1

            flag = ""
            if corners is not None and with_conf < without_conf - 5:
                flag = "  <- flatten HURTS"
                hurt += 1
            if corners is None and frame == "full-frame":
                flag = "  <- outline MISSED"
                missed += 1
            outline = f"{method:10} covers {covers:4.0%}" if corners is not None else "none" + " " * 18
            print(
                f"{folder.name} p{raw.index + 1} {frame} outline {outline} | "
                f"with flatten: conf {with_conf:5.1f}, uncertain {with_unc:5.1%}, {with_words:4d} words | "
                f"without: conf {without_conf:5.1f}, uncertain {without_unc:5.1%}, {without_words:4d} words | "
                f"turned {notes.get('rotation', 0):3d} (osd conf {notes.get('rotation_confidence', 0):5.1f}){flag}",
                flush=True,
            )
    print(f"\n{rows} pages: flatten hurts on {hurt}, outline missed on {missed} full-frame photos")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
