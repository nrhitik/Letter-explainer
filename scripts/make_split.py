"""Randomly split the real letters into "build" and "test" letters, once.

  build  letters we may look at results for while improving prompts and code
  test   letters used only to measure accuracy at the end

The split is written to data/split.yaml and never changed afterwards: if we
re-shuffled after seeing results, the test letters would no longer be a fair
test. A fixed seed makes the split reproducible. Prints letter IDs only.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.make_split
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Letter"
SPLIT_FILE = ROOT / "data" / "split.yaml"
SEED = 2026
BUILD_COUNT = 7


def main() -> int:
    if SPLIT_FILE.exists():
        print(f"{SPLIT_FILE.relative_to(ROOT)} already exists. The split is fixed once made; delete the file only if you really mean to start over.")
        return 1

    letters = sorted(p.name for p in DATA.iterdir() if p.is_dir())
    build = sorted(random.Random(SEED).sample(letters, BUILD_COUNT))
    test = [name for name in letters if name not in build]

    header = (
        f"# Random split made by scripts/make_split.py (seed {SEED}). Do not edit.\n"
        "# build: results may be looked at while improving the tool.\n"
        "# test:  used only to measure accuracy.\n"
    )
    SPLIT_FILE.write_text(header + yaml.safe_dump({"build": build, "test": test}, default_flow_style=None), encoding="utf-8")
    print(f"build ({len(build)}): {', '.join(build)}")
    print(f"test  ({len(test)}): {', '.join(test)}")
    print(f"saved to {SPLIT_FILE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
