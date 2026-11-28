"""Write draft answers for the BUILD or CHECK letters, made by the tool itself, on this computer.

For each letter (listed in data/split.yaml) this runs the full analysis locally
and writes answers.draft.yaml next to the letter's answers.yaml. You then check
every value against the letter, fix it, and save it as answers.yaml.

Never for the final letters: a draft can make you overlook the model's mistakes.
That is acceptable for letters used to improve the tool, but it would inflate
the accuracy measured at the end, so the final letters are filled in from scratch.

Prints only letter IDs and timings, never letter content.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.draft_answers               (all build letters)
    .venv\\Scripts\\python.exe -m scripts.draft_answers --set check   (all check letters)
    .venv\\Scripts\\python.exe -m scripts.draft_answers L004 L008     (only these)
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
import time
from pathlib import Path

import yaml

from letter_explainer.checks import parse_iso_date
from letter_explainer.config import LLM_MODEL
from letter_explainer.extraction import ExtractionError
from letter_explainer.loading import letter_files
from letter_explainer.pipeline import Analysis, analyze_letter

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Letter"
SPLIT = ROOT / "data" / "split.yaml"

HEADER = """\
# DRAFT answers for letter {letter_id}, made by the tool itself ({model}, {today}).
# They CAN BE WRONG. Check every value against the letter: fix mistakes, add
# anything missing (amounts, reference numbers, deadlines) and delete anything
# that is not in the letter. Then save this file as answers.yaml (replacing the
# empty one) and run:  .venv\\Scripts\\python.exe scripts\\check_answers.py
#
# Allowed values:
#   letter_type:            health_insurance | broadcasting_fee | bank | other
#   sender_kind:            public_body | company
#   amounts category:       pay | receive | only_if | info
#   deadlines kind:         fixed_date | relative
#   deadlines unit:         days | weeks | months
#   deadlines starts_from:  receipt (only if the letter says so) | letter_date | unclear
#
# Pages, in the order the tool read them:
{pages}

"""


def to_answers(analysis: Analysis) -> dict:
    """The analysis in the same format as the hand-written answers.yaml."""
    f = analysis.fields
    deadlines = []
    for d in f.deadlines:
        if d.kind == "fixed_date":
            deadlines.append({"kind": "fixed_date", "date": parse_iso_date(d.date) or d.date})
        else:
            deadlines.append({"kind": "relative", "count": d.count, "unit": d.unit, "starts_from": d.starts_from})
    return {
        "letter_type": f.letter_type,
        "sender": f.sender.value,
        "sender_kind": f.sender_kind,
        "letter_date": analysis.letter_date,
        "references": [{"label": r.label, "value": r.value} for r in f.references],
        "amounts": [{"amount": a.amount, "category": a.category} for a in f.amounts],
        "deadlines": deadlines,
        "action_needed": f.action_needed,
        "notes": "",
    }


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("letters", nargs="*", help="build or check letter IDs (default: all letters of --set)")
    parser.add_argument("--set", choices=["build", "check"], default="build", help="which letters, if none are named")
    parser.add_argument("--model", default=LLM_MODEL)
    parser.add_argument("--overwrite", action="store_true", help="replace existing drafts")
    parser.add_argument("--data", type=Path, default=DATA, help=argparse.SUPPRESS)  # for testing
    parser.add_argument("--split", type=Path, default=SPLIT, help=argparse.SUPPRESS)  # for testing
    args = parser.parse_args()

    if not args.split.exists():
        print("No split yet. Run first:  .venv\\Scripts\\python.exe -m scripts.make_split")
        return 1
    split = yaml.safe_load(args.split.read_text(encoding="utf-8"))
    allowed = split["build"] + split.get("check", [])
    refused = [letter for letter in args.letters if letter not in allowed]
    if refused:
        print(f"Refused: {', '.join(refused)} {'is' if len(refused) == 1 else 'are'} not a build or check letter. "
              "Final letters must be answered from scratch.")
        return 1
    if args.set == "check" and "check" not in split:
        print("No check letters yet. Run first:  .venv\\Scripts\\python.exe -m scripts.make_split")
        return 1

    for letter_id in args.letters or split[args.set]:
        folder = args.data / letter_id
        target = folder / "answers.draft.yaml"
        if target.exists() and not args.overwrite:
            print(f"{letter_id}: draft already exists, skipped (use --overwrite to replace it)")
            continue
        files = letter_files(folder)
        started = time.perf_counter()
        try:
            analysis = analyze_letter(files, args.model)
        except ExtractionError as exc:  # our own messages, which never contain letter text
            print(f"{letter_id}: failed ({exc})")
            continue
        except Exception as exc:  # anything else: the kind of error only, never its message
            print(f"{letter_id}: failed ({type(exc).__name__})")
            continue
        pages = "\n".join(f"#   {number}. {path.name}" for number, path in enumerate(files, 1))
        header = HEADER.format(letter_id=letter_id, model=args.model, today=dt.date.today().isoformat(), pages=pages)
        body = yaml.safe_dump(to_answers(analysis), sort_keys=False, allow_unicode=True, default_flow_style=False)
        target.write_text(header + body, encoding="utf-8")
        print(f"{letter_id}: draft written ({time.perf_counter() - started:.0f} s)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
