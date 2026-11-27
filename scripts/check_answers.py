"""Check the hand-written answer files (data/Letter/*/answers.yaml) for mistakes.

It reports only the letter ID and the name of the field with a problem, never
the values written in the file, so the output never contains letter content.
See letter_explainer/answers.py for what is checked.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.check_answers
    .venv\\Scripts\\python.exe -m scripts.check_answers L003 L007
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # also works when started as  python scripts\check_answers.py
    sys.path.insert(0, str(ROOT))

from letter_explainer.answers import LETTER_TYPES, check, load  # noqa: E402

DEFAULT_DATA = ROOT / "data" / "Letter"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("letters", nargs="*", help="letter IDs to check, e.g. L003 (default: all)")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="folder that holds the letter folders")
    args = parser.parse_args()

    folders = sorted(p for p in args.data.iterdir() if p.is_dir())
    if args.letters:
        folders = [f for f in folders if f.name in set(args.letters)]

    statuses: Counter[str] = Counter()
    types: Counter[str] = Counter()
    for folder in folders:
        path = folder / "answers.yaml"
        if not path.exists():
            print(f"{folder.name}  ERROR  no answers.yaml")
            statuses["ERROR"] += 1
            continue
        data, problem = load(path)
        if problem:
            print(f"{folder.name}  ERROR  {problem}")
            statuses["ERROR"] += 1
            continue

        report = check(data)
        status = report.status()
        statuses[status] += 1
        letter_type = data.get("letter_type")
        types[letter_type if letter_type in LETTER_TYPES else "missing or invalid"] += 1

        if status in ("ok", "not started"):
            print(f"{folder.name}  {status}")
        elif status == "incomplete":
            print(f"{folder.name}  incomplete: {', '.join(report.missing)}")
        else:
            print(f"{folder.name}  ERROR")
            for error in report.errors:
                print(f"        - {error}")
            if report.missing:
                print(f"        - still empty: {', '.join(report.missing)}")

    print()
    print(f"{len(folders)} files: " + ", ".join(f"{n} {s}" for s, n in sorted(statuses.items())))
    print("Letter types: " + ", ".join(f"{t} {n}" for t, n in sorted(types.items())))
    return 1 if statuses["ERROR"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
