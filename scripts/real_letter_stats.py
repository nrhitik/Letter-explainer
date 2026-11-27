"""Numbers-only statistics on how the reading step copes with the real letters.

Prints counts and averages only. It never prints text, words or images from
the letters, so its output is safe to share.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.real_letter_stats
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

from letter_explainer.loading import letter_files
from letter_explainer.reading import read_letter

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Letter"
UNCERTAIN = 60  # words with OCR confidence below this count as uncertain


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    totals: Counter[str] = Counter()
    rotations: Counter[int] = Counter()
    confidences: list[float] = []
    skews: list[float] = []
    seconds_total = 0.0

    for folder in sorted(p for p in DATA.iterdir() if p.is_dir()):
        started = time.perf_counter()
        try:
            document = read_letter(letter_files(folder))
        except Exception as exc:  # report the kind of error only, never its message
            print(f"{folder.name}: failed ({type(exc).__name__})")
            totals["failed letters"] += 1
            continue
        seconds = time.perf_counter() - started
        seconds_total += seconds

        pages = len(document.pages)
        ocr_pages = [p for p in document.pages if p.source == "ocr"]
        outlines = sum(1 for p in ocr_pages if p.notes.get("page_outline_found"))
        turned = sum(1 for p in ocr_pages if p.notes.get("rotation"))
        letter_conf = [w.confidence for p in ocr_pages for w in p.words]
        uncertain = sum(c < UNCERTAIN for c in letter_conf)

        totals["letters"] += 1
        totals["pages"] += pages
        totals["ocr pages"] += len(ocr_pages)
        totals["pdf text pages"] += pages - len(ocr_pages)
        totals["outline found"] += outlines
        totals["words"] += sum(len(p.words) for p in document.pages)
        for p in ocr_pages:
            rotations[p.notes.get("rotation", 0)] += 1
            skews.append(abs(p.notes.get("skew_degrees", 0.0)))
        confidences += letter_conf

        avg = f"{sum(letter_conf) / len(letter_conf):5.1f}" if letter_conf else "  n/a"
        share = f"{uncertain / len(letter_conf):5.1%}" if letter_conf else "  n/a"
        print(
            f"{folder.name}: {pages} page(s), outline found {outlines}/{len(ocr_pages)}, turned {turned}, "
            f"avg confidence {avg}, uncertain words {share}, {seconds / max(pages, 1):4.1f} s/page",
            flush=True,
        )

    if not totals["letters"]:
        print("No letters read.")
        return 1
    print("\n=== Overall ===")
    print(f"letters read:          {totals['letters']} (failed: {totals['failed letters']})")
    print(f"pages:                 {totals['pages']} ({totals['ocr pages']} OCR, {totals['pdf text pages']} PDF text)")
    print(f"page outline found:    {totals['outline found']}/{totals['ocr pages']} OCR pages")
    print(f"pages turned:          " + ", ".join(f"{deg} deg: {n}" for deg, n in sorted(rotations.items())))
    if skews:
        print(f"straightened by:       average {sum(skews) / len(skews):.1f} deg, largest {max(skews):.1f} deg")
    if confidences:
        print(f"average confidence:    {sum(confidences) / len(confidences):.1f}")
        print(f"uncertain words:       {sum(c < UNCERTAIN for c in confidences) / len(confidences):.1%} (confidence < {UNCERTAIN})")
    print(f"total words:           {totals['words']}")
    print(f"time per page:         {seconds_total / totals['pages']:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
