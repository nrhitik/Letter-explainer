"""Numbers-only diagnosis of the weak spots found by scripts/evaluate.py on the build letters.

Uses the tool's answers saved by the latest build evaluation and re-reads the
letters locally. Prints counts, similarity scores and categories only, never
letter text, names, amounts or dates.

  amounts    are the amounts the tool missed in the OCR text at all?
             (no: an OCR problem; yes: the model skipped them)
  senders    how similar the tool's sender name is to yours, when scored wrong
  deadlines  what kind of date the tool's extra "deadlines" are

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.diagnose_build
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from rapidfuzz import fuzz

from letter_explainer.answers import load
from letter_explainer.checks import parse_iso_date
from letter_explainer.loading import letter_files
from letter_explainer.reading import read_letter
from letter_explainer.scoring import _as_date, expected_senders, is_iban, normalize_reference, parse_amount, same_sender

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Letter"
EVAL = ROOT / "outputs" / "eval"


def initials(name: str) -> str:
    return "".join(word[0] for word in re.findall(r"[A-Za-zÄÖÜäöüß]+", name)).lower()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    model = sys.argv[1].replace(":", "-") if len(sys.argv) > 1 else ""  # optional: only runs of this model
    runs = sorted(p for p in EVAL.glob(f"*_build_*{model}") if (p / "predictions.json").exists())
    if not runs:
        print("No build evaluation yet. Run first:  .venv\\Scripts\\python.exe -m scripts.evaluate")
        return 1
    predictions = json.loads((runs[-1] / "predictions.json").read_text(encoding="utf-8"))
    print(f"Using {runs[-1].name}\n")

    for letter, predicted in predictions.items():
        expected, _ = load(DATA / letter / "answers.yaml")
        fields = predicted["fields"]
        text = read_letter(letter_files(DATA / letter)).text
        in_text = {parse_amount(token) for token in re.findall(r"\d[\d.,]*", text)}
        letter_date = _as_date(expected["letter_date"])
        print(f"== {letter} ({len(text)} characters of OCR text)")

        # References the tool missed: written differently, or really missing?
        given_refs = [normalize_reference(r["value"]) for r in fields["references"]]
        missed_refs = [
            normalize_reference(r["value"])
            for r in expected.get("references") or []
            if not is_iban(r.get("label"), r["value"])
            and not any(normalize_reference(r["value"]) == g for g in given_refs)
        ]
        if missed_refs:
            inside = sum(any(m in g for g in given_refs) for m in missed_refs)
            in_ocr = sum(m in normalize_reference(text) for m in missed_refs)
            print(f"   references: {len(missed_refs)} not given exactly; {inside} of those appear inside a longer value "
                  f"the tool gave; {in_ocr} appear in the OCR text")

        # Amounts
        wanted = [parse_amount(a["amount"]) for a in expected.get("amounts") or []]
        given = {parse_amount(a["amount"]) for a in fields["amounts"]}
        missed = [w for w in wanted if w not in given]
        if missed:
            print(f"   amounts: {len(missed)} of {len(wanted)} missed by the tool; "
                  f"{sum(m in in_text for m in missed)} of those are in the OCR text, "
                  f"{sum(m not in in_text for m in missed)} are not (misread or missing)")

        # Sender
        names = expected_senders(expected)
        if not any(same_sender(name, fields["sender"]["value"]) for name in names):
            b = fields["sender"]["value"]
            a = max(names, key=lambda name: fuzz.token_set_ratio(name.lower(), b.lower()))  # the closest one
            abbreviation = initials(a) == b.lower().replace(" ", "") or initials(b) == a.lower().replace(" ", "")
            print(f"   sender: similarity {fuzz.token_set_ratio(a.lower(), b.lower()):.0f}/100, "
                  f"words {len(a.split())} (yours) vs {len(b.split())} (tool), one is the initials of the other: {abbreviation}")

        # Deadlines the tool gave that are not in the answer key
        expected_dates = {_as_date(d.get("date")) for d in expected.get("deadlines") or [] if d["kind"] == "fixed_date"}
        expected_spans = {(d.get("count"), d.get("unit")) for d in expected.get("deadlines") or [] if d["kind"] == "relative"}
        for d in fields["deadlines"]:
            if d["kind"] == "fixed_date":
                date = parse_iso_date(d["date"])
                if date in expected_dates:
                    continue
                if date is None:
                    print("   extra deadline: fixed date that is not a valid date")
                    continue
                printed = date.strftime("%d.%m.%Y") in text
                offset = (date - letter_date).days if letter_date else None
                where = "?" if offset is None else ("before the letter date" if offset < 0 else "the letter date itself" if offset == 0 else f"{offset} days after the letter date")
                print(f"   extra deadline: fixed date, {where}, printed in the letter as DD.MM.YYYY: {printed}")
            elif (d["count"], d["unit"]) not in expected_spans:
                print(f"   extra deadline: relative, {d['count']} {d['unit']}, starts from {d['starts_from']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
