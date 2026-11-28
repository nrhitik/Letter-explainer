"""Randomly split the real letters, once.

  build  letters we may look at results for while improving prompts and code
  test   the other letters, split again into two halves:
    check  measured first; results may be looked at, and the tool improved
    final  measured once, at the very end: the honest number for the README

The split is written to data/split.yaml and never changed afterwards: if we
re-shuffled after seeing results, the test letters would no longer be a fair
test. Fixed seeds make it reproducible. Prints letter IDs only.

Run once to make build/test. If split.yaml already has build/test but no
check/final, running it again adds the halves and leaves build/test as they are.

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
HALVES_SEED = 2027  # for splitting the test letters into check and final


def halves(test: list[str]) -> tuple[list[str], list[str]]:
    """The test letters split at random into check and final (half each)."""
    check = sorted(random.Random(HALVES_SEED).sample(sorted(test), len(test) // 2))
    return check, [name for name in sorted(test) if name not in check]


def write(split: dict) -> None:
    header = (
        f"# Random split made by scripts/make_split.py (seeds {SEED} and {HALVES_SEED}). Do not edit.\n"
        "# build: results may be looked at while improving the tool.\n"
        "# test:  the other letters = check + final.\n"
        "# check: measured first; results may be looked at.\n"
        "# final: measured once, at the very end.\n"
    )
    SPLIT_FILE.write_text(header + yaml.safe_dump(split, default_flow_style=None, sort_keys=False), encoding="utf-8")


def main() -> int:
    if SPLIT_FILE.exists():
        split = yaml.safe_load(SPLIT_FILE.read_text(encoding="utf-8"))
        if "check" in split or "final" in split:
            print(f"{SPLIT_FILE.relative_to(ROOT)} is complete. The split is fixed once made; delete the file only if you really mean to start over.")
            return 1
        check, final = halves(split["test"])
        write({"build": split["build"], "test": split["test"], "check": check, "final": final})
        if yaml.safe_load(SPLIT_FILE.read_text(encoding="utf-8"))["test"] != split["test"]:
            raise SystemExit("The test letters changed while writing: please check split.yaml")
        print(f"check ({len(check)}): {', '.join(check)}")
        print(f"final ({len(final)}): {', '.join(final)}")
        print(f"added to {SPLIT_FILE.relative_to(ROOT)}; build and test unchanged")
        return 0

    letters = sorted(p.name for p in DATA.iterdir() if p.is_dir())
    build = sorted(random.Random(SEED).sample(letters, BUILD_COUNT))
    test = [name for name in letters if name not in build]
    check, final = halves(test)
    write({"build": build, "test": test, "check": check, "final": final})
    print(f"build ({len(build)}): {', '.join(build)}")
    print(f"check ({len(check)}): {', '.join(check)}")
    print(f"final ({len(final)}): {', '.join(final)}")
    print(f"saved to {SPLIT_FILE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
