"""Measure OCR quality on the made-up letter images, with and without cleanup.

Every generated page is read, and the result compared with the typed original:
  CER        character error rate: share of characters that are wrong (0% = perfect)
  key facts  amounts, dates and reference numbers found exactly, character for character
             (these matter most: one wrong digit in an amount is a real problem)

Configurations:
  none       the raw image straight into Tesseract
  all        every cleanup step
  --ablation also "all but one step", to see what each step adds

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.make_test_images      (once, creates the images)
    .venv\\Scripts\\python.exe -m scripts.ocr_check
    .venv\\Scripts\\python.exe -m scripts.ocr_check --ablation
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from letter_explainer.preprocess import ALL_STEPS
from letter_explainer.reading import read_letter

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
GENERATED = SAMPLES / "generated"
OUTPUT_DIR = ROOT / "outputs" / "ocr_check"

KEY_FACTS = {
    "health_insurance_01": ["BV-2026-448812", "A123456789", "12.11.2026", "245,67", "vier Wochen"],
    "bank_01": ["7781 2345", "03.11.2026", "01.02.2027", "15.01.2027", "4,90", "6,90", "12,00"],
    "rundfunk_01": ["123 456 789", "20.11.2026", "15.11.2026", "55,08", "8,00", "zwei Wochen"],
}


def normalize(text: str) -> str:
    return " ".join(text.split())


def character_error_rate(ocr_text: str, truth: str) -> float:
    truth = normalize(truth)
    return Levenshtein.distance(normalize(ocr_text), truth) / max(len(truth), 1)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ablation", action="store_true", help="also run every 'all but one step' configuration")
    args = parser.parse_args()

    if not GENERATED.exists():
        print("No test images yet. Run first:  .venv\\Scripts\\python.exe -m scripts.make_test_images")
        return 1

    configs = {"none": frozenset(), "all": ALL_STEPS}
    if args.ablation:
        configs |= {f"all-{step}": ALL_STEPS - {step} for step in sorted(ALL_STEPS)}

    rows = []
    for folder in sorted(p for p in GENERATED.iterdir() if p.is_dir()):
        truth = (SAMPLES / f"{folder.name}.txt").read_text(encoding="utf-8")
        keys = KEY_FACTS[folder.name]
        for file in sorted(folder.glob("*.jpg")) + sorted(folder.glob("*.pdf")):
            for config_name, steps in configs.items():
                if file.name == "digital.pdf" and config_name != "none":
                    continue  # real PDF text: no OCR involved, cleanup does not apply
                started = time.perf_counter()
                document = read_letter([file], steps)
                seconds = time.perf_counter() - started
                text = normalize(document.text)
                missing = [k for k in keys if k not in text]
                row = {
                    "letter": folder.name,
                    "variant": file.stem if file.suffix == ".jpg" else f"{file.stem}_pdf",
                    "config": config_name,
                    "source": document.pages[0].source,
                    "cer": round(character_error_rate(document.text, truth), 4),
                    "keys_found": len(keys) - len(missing),
                    "keys_total": len(keys),
                    "keys_missing": missing,
                    "seconds": round(seconds, 1),
                    "notes": {k: v for k, v in document.pages[0].notes.items() if k != "origin"},
                }
                rows.append(row)
                print(
                    f"{folder.name:20} {row['variant']:14} {config_name:16} CER {row['cer']:6.1%}  "
                    f"keys {row['keys_found']}/{row['keys_total']}  {seconds:5.1f}s  {row['notes']}",
                    flush=True,
                )

    # Summary: one line per variant, one column per configuration (summed over the letters)
    variants = list(dict.fromkeys(r["variant"] for r in rows))
    by = defaultdict(list)
    for r in rows:
        by[(r["variant"], r["config"])].append(r)

    def cell(variant: str, config: str, what: str) -> str:
        group = by.get((variant, config))
        if not group:
            return "-"
        if what == "cer":
            return f"{sum(r['cer'] for r in group) / len(group):.1%}"
        return f"{sum(r['keys_found'] for r in group)}/{sum(r['keys_total'] for r in group)}"

    for title, what in (("Character error rate (lower is better)", "cer"), ("Key facts found exactly", "keys")):
        print(f"\n=== {title} ===")
        print(f"{'variant':14}" + "".join(f"{c:>13}" for c in configs))
        for v in variants:
            print(f"{v:14}" + "".join(f"{cell(v, c, what):>13}" for c in configs))

    print("\n=== Seconds per page (average) ===")
    for c in configs:
        group = [r for r in rows if r["config"] == c]
        print(f"{c:16} {sum(r['seconds'] for r in group) / len(group):5.1f}s")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUTPUT_DIR / f"ocr_check_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"\nDetails saved to {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
