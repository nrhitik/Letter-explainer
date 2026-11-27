"""Numbers-only diagnosis of the weak spots found by scripts/evaluate.py on the build letters.

Uses the tool's answers saved by the latest build evaluation and re-reads the
letters locally. Prints counts, similarity scores and categories only, never
letter text, names, amounts or dates.

  references        are the missed ones written differently, or really missing?
  amounts           are the amounts the tool missed in the OCR text at all?
                    (no: an OCR problem; yes: the model skipped them)
  senders           how similar the tool's sender name is to yours, when scored wrong
  extra deadlines   what kind of date the tool's extra "deadlines" are
  missed deadlines  is the deadline written in the OCR text? did the tool give a
                    near one instead? did our filter drop it? (for this the model
                    is asked again, without the filter, for those letters only)

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.diagnose_build [model]
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sys
from pathlib import Path

from rapidfuzz import fuzz

from letter_explainer.answers import load
from letter_explainer.checks import parse_iso_date
from letter_explainer.extraction import extract_fields
from letter_explainer.loading import letter_files
from letter_explainer.pipeline import drop_unusable_deadlines
from letter_explainer.reading import read_letter
from letter_explainer.scoring import _as_date, expected_senders, is_iban, normalize_reference, parse_amount, same_sender

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Letter"
EVAL = ROOT / "outputs" / "eval"

NUMBER_WORDS = {"ein": 1, "eine": 1, "einem": 1, "einen": 1, "einer": 1, "eines": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5,
                "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "vierzehn": 14,
                "einundzwanzig": 21, "dreißig": 30}
UNITS = {"tag": "days", "woche": "weeks", "monat": "months"}
MONTHS = {"januar": 1, "jänner": 1, "februar": 2, "märz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7,
          "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}


def initials(name: str) -> str:
    return "".join(word[0] for word in re.findall(r"[A-Za-zÄÖÜäöüß]+", name)).lower()


def spans_in(text: str) -> set[tuple[int, str]]:
    """Time spans written as number + unit, e.g. '2 Wochen', 'zwei Wochen', 'eines Monats' -> (2, 'weeks').

    Also compounds and words split over a line: '14 Kalendertagen', 'Monatsfrist', 'Wo-\\nchen'.
    """
    flat = re.sub(r"-\s*\n\s*", "", text.lower())
    found = set()
    for number, unit in re.findall(r"\b(\d{1,3}|[a-zäöüß]+)\s+[a-zäöüß]*?(tag|woche|monat)", flat):
        count = int(number) if number.isdigit() else NUMBER_WORDS.get(number)
        if count:
            found.add((count, UNITS[unit]))
    for unit in re.findall(r"(woche|monat)s?frist", flat):
        found.add((1, UNITS[unit]))
    return found


def unit_words_in(text: str) -> set[str]:
    """Which time units appear anywhere in the text, even without a number."""
    flat = re.sub(r"-\s*\n\s*", "", text.lower())
    return {UNITS[u] for u in re.findall(r"(tag|woche|monat)", flat)}


def dates_in(text: str) -> set[dt.date]:
    """Dates written as 15.12.2026, 15.12.26, 5. 6. 2026 or 15. Dezember 2026."""
    found = set()
    numeric = re.findall(r"\b(\d{1,2})\s?\.\s?(\d{1,2})\s?\.\s?(\d{4}|\d{2})\b", text)
    named = [(d, MONTHS.get(m.lower()), y) for d, m, y in re.findall(r"\b(\d{1,2})\.\s?([A-Za-zäÄ]+)\s+(\d{4})\b", text)]
    for day, month, year in numeric + named:
        try:
            found.add(dt.date(int(year) + (2000 if len(str(year)) == 2 else 0), int(month), int(day)))
        except (TypeError, ValueError):
            pass
    return found


def missed_deadlines(expected: list[dict], given: list[dict]) -> list[dict]:
    """The expected deadlines the tool did not give (matched the same way as in scoring.py)."""
    left, missed = list(given), []
    for want in expected:
        if want["kind"] == "fixed_date":
            match = next((g for g in left if g["kind"] == "fixed_date" and parse_iso_date(g["date"]) == _as_date(want.get("date"))), None)
        else:
            match = next((g for g in left if g["kind"] == "relative" and g["count"] == want.get("count") and g["unit"] == want.get("unit")), None)
        if match:
            left.remove(match)
        else:
            missed.append(want)
    return missed


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    model = sys.argv[1].replace(":", "-") if len(sys.argv) > 1 else ""  # optional: only runs of this model
    runs = sorted(p for p in EVAL.glob(f"*_build_*{model}") if (p / "predictions.json").exists())
    if not runs:
        print("No build evaluation yet. Run first:  .venv\\Scripts\\python.exe -m scripts.evaluate")
        return 1
    predictions = json.loads((runs[-1] / "predictions.json").read_text(encoding="utf-8"))
    model_used = json.loads((runs[-1] / "summary.json").read_text(encoding="utf-8"))["model"]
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

        # Deadlines in the answer key that the tool did not give
        missed_dl = missed_deadlines(expected.get("deadlines") or [], fields["deadlines"])
        if not missed_dl:
            continue
        try:
            raw = extract_fields(text, model_used)  # asked again, before our filter
        except Exception as exc:  # our ExtractionError messages never contain letter text
            print(f"   asked again: failed ({type(exc).__name__})")
            raw = None
        dropped = []
        if raw is not None:
            kept = drop_unusable_deadlines(raw)
            dropped = [d for d in raw.deadlines if d not in kept.deadlines]
            same = kept.model_dump()["deadlines"] == fields["deadlines"]
            print(f"   asked again: same deadlines as the evaluation run: {same}; "
                  f"deadlines our filter drops: {len(dropped)} (their quote has a number + time unit: "
                  f"{sum(bool(spans_in(d.quote)) for d in dropped)}, a date: {sum(bool(dates_in(d.quote)) for d in dropped)})")
        text_dates, text_spans = dates_in(text), spans_in(text)
        given_fixed = [parse_iso_date(g["date"]) for g in fields["deadlines"] if g["kind"] == "fixed_date"]
        given_relative = [g for g in fields["deadlines"] if g["kind"] == "relative"]
        for want in missed_dl:
            if want["kind"] == "fixed_date":
                target = _as_date(want.get("date"))
                nearest = min((abs((g - target).days) for g in given_fixed if g and target), default=None)
                print(f"   missed deadline: fixed date; written in the OCR text: {target in text_dates}; "
                      f"the tool's nearest fixed date: {'none' if nearest is None else f'{nearest} days off'}; "
                      f"in a quote our filter dropped: {any(target in dates_in(d.quote) for d in dropped)}")
            else:
                span = (want.get("count"), want.get("unit"))
                length = {"days": 1, "weeks": 7}
                same_length = span[1] in length and any(
                    u in length and c * length[u] == span[0] * length[span[1]] for c, u in text_spans if (c, u) != span)
                print(f"   missed deadline: relative; its unit appears anywhere in the OCR text: {span[1] in unit_words_in(text)}, "
                      f"written as number + unit: {span in text_spans}, "
                      f"written another way of the same length (e.g. 14 Tage = 2 weeks): {same_length}; "
                      f"the tool gave the same number with another unit: {any(g['count'] == span[0] for g in given_relative)}, "
                      f"the same unit with another number: {any(g['unit'] == span[1] for g in given_relative)}; "
                      f"in a quote our filter dropped: {any(span in spans_in(d.quote) for d in dropped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
