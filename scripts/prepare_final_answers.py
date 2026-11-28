"""Give each FINAL letter an empty answer form with only the key fields.

The final letters are answered from scratch, by hand, without running the tool
on them first. To keep that manageable, their answer files ask only for the key
fields ("scope: key_fields"): no reference numbers, and only the amounts to pay
or receive.

A form is written only where answers.yaml is missing or completely empty, so
nothing you have typed is ever replaced. Prints letter IDs only.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.prepare_final_answers
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from letter_explainer.answers import is_empty, load

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Letter"
SPLIT = ROOT / "data" / "split.yaml"

FORM = """\
# Answers for {letter_id}, a FINAL letter. Fill this in yourself, from the letter
# only. Do not run the app or any script on this letter before you are done.
#
# Only the key fields are needed: no reference numbers, and only the money you
# have to pay or will receive. Leave the "scope" line as it is.
# When done, run:  .venv\\Scripts\\python.exe scripts\\check_answers.py
#
# Allowed values:
#   letter_type:            health_insurance | broadcasting_fee | bank | other
#   sender:                 the sender's name, e.g. Techniker Krankenkasse
#                           (or a list of acceptable names)
#   sender_kind:            public_body (an authority, a statutory health insurer
#                           (every "Krankenkasse"), the Beitragsservice) | company
#   letter_date:            YYYY-MM-DD, e.g. 2026-06-05 for 5 June 2026
#   amounts category:       pay | receive
#   deadlines kind:         fixed_date (give date) | relative (give count, unit, starts_from)
#   deadlines unit:         days | weeks | months
#   deadlines starts_from:  receipt (only if the letter says so) | letter_date | unclear
#   action_needed:          true | false
#
# Example, for a letter asking you to pay 55,08 Euro within two weeks:
#   amounts:
#     - amount: "55,08"
#       category: pay
#   deadlines:
#     - kind: relative
#       count: 2
#       unit: weeks
#       starts_from: unclear
#   (or, for a date:  - kind: fixed_date
#                       date: 2027-01-15)
# Leave amounts: [] and deadlines: [] if there are none.

scope: key_fields
letter_type:
sender:
sender_kind:
letter_date:
amounts: []
deadlines: []
action_needed:
notes: ""
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=DATA, help=argparse.SUPPRESS)  # for testing
    parser.add_argument("--split", type=Path, default=SPLIT, help=argparse.SUPPRESS)  # for testing
    args = parser.parse_args()

    split = yaml.safe_load(args.split.read_text(encoding="utf-8")) if args.split.exists() else {}
    if "final" not in split:
        print("No final letters yet. Run first:  .venv\\Scripts\\python.exe -m scripts.make_split")
        return 1
    for letter_id in split["final"]:
        target = args.data / letter_id / "answers.yaml"
        if target.exists():
            data, problem = load(target)
            if problem or not is_empty(data):
                print(f"{letter_id}: kept as it is (something is already filled in)")
                continue
        target.write_text(FORM.format(letter_id=letter_id), encoding="utf-8")
        print(f"{letter_id}: answer form written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
