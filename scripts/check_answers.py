"""Check the hand-written answer files (data/Letter/*/answers.yaml) for mistakes.

It reports only the letter ID and the name of the field with a problem, never
the values written in the file, so the output never contains letter content.

Each file ends up in one of four states:
  not started  - nothing filled in yet
  incomplete   - some required fields are still empty
  ERROR        - something is filled in wrongly (typo, wrong format)
  ok           - complete and valid

Usage (from the project folder):
    .venv\\Scripts\\python.exe scripts\\check_answers.py
    .venv\\Scripts\\python.exe scripts\\check_answers.py L003 L007
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "Letter"

# Allowed values. Keep in sync with the extraction schema.
LETTER_TYPES = {"health_insurance", "broadcasting_fee", "bank", "other"}
SENDER_KINDS = {"public_body", "company"}
AMOUNT_CATEGORIES = {"pay", "receive", "only_if", "info"}
DEADLINE_KINDS = {"fixed_date", "relative"}
UNITS = {"days", "weeks", "months"}
STARTS_FROM = {"receipt", "letter_date", "unclear"}

TOP_KEYS = {"letter_type", "sender", "sender_kind", "letter_date", "references", "amounts", "deadlines", "action_needed", "notes"}
REFERENCE_KEYS = {"label", "value"}
AMOUNT_KEYS = {"amount", "category"}
DEADLINE_KEYS = {"kind", "date", "count", "unit", "starts_from"}
REQUIRED = ["letter_type", "sender", "sender_kind", "letter_date", "action_needed"]


class Report:
    """Collects the problems found in one answer file."""

    def __init__(self) -> None:
        self.missing: list[str] = []  # field is empty -> not filled in yet
        self.errors: list[str] = []  # field is filled in wrongly

    def status(self) -> str:
        if self.errors:
            return "ERROR"
        if len(self.missing) >= len(REQUIRED) and all(f in self.missing for f in REQUIRED):
            return "not started"
        return "incomplete" if self.missing else "ok"


def is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def check_keys(r: Report, where: str, item: dict, allowed: set[str]) -> None:
    for key in item:
        if key in allowed:
            continue
        # Show the name only if it looks like a field name, so letter text never leaks.
        if isinstance(key, str) and re.fullmatch(r"[a-z_]{1,30}", key):
            r.errors.append(f"{where}: unknown field '{key}' (typo?)")
        else:
            r.errors.append(f"{where}: a line that is not one of the fields (typo?)")


def check_choice(r: Report, field: str, value: object, allowed: set[str]) -> None:
    if is_blank(value):
        r.missing.append(field)
    elif value not in allowed:
        r.errors.append(f"{field} must be one of: {', '.join(sorted(allowed))}")


def check_text(r: Report, field: str, value: object) -> None:
    if is_blank(value):
        r.missing.append(field)
    elif not isinstance(value, str):
        r.errors.append(f"{field} must be text: put it in quotes")


def check_date(r: Report, field: str, value: object) -> None:
    # YAML turns 2026-11-03 into a date by itself; anything else stays text.
    if is_blank(value):
        r.missing.append(field)
    elif not isinstance(value, dt.date):
        r.errors.append(f"{field} must be a date written as YYYY-MM-DD")


def check_list(r: Report, field: str, value: object) -> list:
    """Return the list, or [] after noting the problem."""
    if value is None:
        return []
    if not isinstance(value, list):
        r.errors.append(f"{field} must be a list (or [] if there are none)")
        return []
    return value


def check_file(data: dict) -> Report:
    r = Report()
    check_keys(r, "top level", data, TOP_KEYS)

    check_choice(r, "letter_type", data.get("letter_type"), LETTER_TYPES)
    check_text(r, "sender", data.get("sender"))
    check_choice(r, "sender_kind", data.get("sender_kind"), SENDER_KINDS)
    check_date(r, "letter_date", data.get("letter_date"))

    for i, ref in enumerate(check_list(r, "references", data.get("references")), 1):
        where = f"references[{i}]"
        if not isinstance(ref, dict):
            r.errors.append(f"{where} must have label and value")
            continue
        check_keys(r, where, ref, REFERENCE_KEYS)
        check_text(r, f"{where}.label", ref.get("label"))
        # Must be text: YAML would turn 0123 into the number 83 and drop leading zeros.
        check_text(r, f"{where}.value", ref.get("value"))

    for i, amount in enumerate(check_list(r, "amounts", data.get("amounts")), 1):
        where = f"amounts[{i}]"
        if not isinstance(amount, dict):
            r.errors.append(f"{where} must have amount and category")
            continue
        check_keys(r, where, amount, AMOUNT_KEYS)
        check_text(r, f"{where}.amount", amount.get("amount"))
        check_choice(r, f"{where}.category", amount.get("category"), AMOUNT_CATEGORIES)

    for i, deadline in enumerate(check_list(r, "deadlines", data.get("deadlines")), 1):
        where = f"deadlines[{i}]"
        if not isinstance(deadline, dict):
            r.errors.append(f"{where} must have kind and its details")
            continue
        check_keys(r, where, deadline, DEADLINE_KEYS)
        kind = deadline.get("kind")
        check_choice(r, f"{where}.kind", kind, DEADLINE_KINDS)
        if kind == "fixed_date":
            check_date(r, f"{where}.date", deadline.get("date"))
            for extra in ("count", "unit", "starts_from"):
                if not is_blank(deadline.get(extra)):
                    r.errors.append(f"{where}.{extra} is only for relative deadlines")
        elif kind == "relative":
            count = deadline.get("count")
            if is_blank(count):
                r.missing.append(f"{where}.count")
            elif isinstance(count, bool) or not isinstance(count, int) or count <= 0:
                r.errors.append(f"{where}.count must be a whole number, e.g. 2")
            check_choice(r, f"{where}.unit", deadline.get("unit"), UNITS)
            check_choice(r, f"{where}.starts_from", deadline.get("starts_from"), STARTS_FROM)
            if not is_blank(deadline.get("date")):
                r.errors.append(f"{where}.date is only for fixed_date deadlines")

    action = data.get("action_needed")
    if action is None:
        r.missing.append("action_needed")
    elif not isinstance(action, bool):
        r.errors.append("action_needed must be true or false")

    notes = data.get("notes")
    if notes is not None and not isinstance(notes, str):
        r.errors.append("notes must be text: put it in quotes")

    return r


def load(path: Path) -> tuple[dict | None, str | None]:
    """Read one YAML file. Errors mention only the line number, never the line itself."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.MarkedYAMLError as exc:
        line = exc.problem_mark.line + 1 if exc.problem_mark else "?"
        return None, f"cannot be read: {exc.problem or 'format error'} (line {line})"
    except yaml.YAMLError:
        return None, "cannot be read: format error"
    except ValueError:  # e.g. 2026-13-01: YAML tries to build an impossible date
        return None, "cannot be read: contains an impossible date"
    if data is None:
        return {}, None
    if not isinstance(data, dict):
        return None, "cannot be read: expected 'field: value' lines"
    return data, None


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

        report = check_file(data)
        status = report.status()
        statuses[status] += 1
        letter_type = data.get("letter_type")
        types[letter_type if letter_type in LETTER_TYPES else "missing or invalid"] += 1

        if status == "ok" or status == "not started":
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
