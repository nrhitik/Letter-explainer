"""Create made-up letter images and PDFs from samples/*.txt in samples/generated/.

For each sample letter: one JPG per variant (clean, tilt, shadow, photo,
photo_shadow, sideways, low_quality), a scanned PDF and a digital PDF.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.make_test_images
"""

from __future__ import annotations

from pathlib import Path

from letter_explainer import synthetic

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
OUTPUT = SAMPLES / "generated"


def main() -> None:
    for seed, sample in enumerate(sorted(SAMPLES.glob("*.txt"))):
        text = sample.read_text(encoding="utf-8")
        page = synthetic.render_letter(text)
        folder = OUTPUT / sample.stem
        folder.mkdir(parents=True, exist_ok=True)
        for name, make in synthetic.VARIANTS.items():
            synthetic.save_jpg(make(page, seed), folder / f"{name}.jpg")
        synthetic.scanned_pdf(page, folder / "scanned.pdf")
        synthetic.digital_pdf(text, folder / "digital.pdf")
        print(f"{sample.stem}: {len(synthetic.VARIANTS)} images + 2 PDFs -> {folder.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
