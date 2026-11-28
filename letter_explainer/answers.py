"""The hand-written correct answers (answers.yaml): reading and checking them.

Problems are reported with field names only, never with the values written in
the file, so messages never contain letter content.

Each file ends up in one of four states:
  not started  - nothing filled in yet
  incomplete   - some required fields are still empty
  ERROR        - something is filled in wrongly (typo, wrong format)
  ok           - complete and valid

A file with "scope: key_fields" (used for the final letters) gives only the key
fields: no reference numbers, and only the amounts to pay or receive. Scoring
then leaves out reference numbers and the other amounts.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import get_args

import yaml

from .schema import AmountCategory, DeadlineKind, LetterType, SenderKind, StartsFrom, TimeUnit

# Allowed values come straight from the extraction schema, so they can never drift apart.
LETTER_TYPES = set(get_args(LetterType))
SENDER_KINDS = set(get_args(SenderKind))
AMOUNT_CATEGORIES = set(get_args(AmountCategory))
DEADLINE_KINDS = set(get_args(DeadlineKind))
UNITS = set(get_args(TimeUnit))
STARTS_FROM = set(get_args(StartsFrom))

TOP_KEYS = {"scope", "letter_type", "sender", "sender_kind", "letter_date", "references", "amounts", "deadlines", "action_needed", "notes"}
SCOPES = {"all_fields", "key_fields"}  # no scope line: all_fields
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
        if all(f in self.missing for f in REQUIRED):
            return "not started"
        return "incomplete" if self.missing else "ok"


def is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _check_keys(r: Report, where: str, item: dict, allowed: set[str]) -> None:
    for key in item:
        if key in allowed:
            continue
        # Show the name only if it looks like a field name, so letter text never leaks.
        if isinstance(key, str) and re.fullmatch(r"[a-z_]{1,30}", key):
            r.errors.append(f"{where}: unknown field '{key}' (typo?)")
        else:
            r.errors.append(f"{where}: a line that is not one of the fields (typo?)")


def _check_choice(r: Report, field: str, value: object, allowed: set[str]) -> None:
    if is_blank(value):
        r.missing.append(field)
    elif value not in allowed:
        r.errors.append(f"{field} must be one of: {', '.join(sorted(allowed))}")


def _check_text(r: Report, field: str, value: object) -> None:
    if is_blank(value):
        r.missing.append(field)
    elif not isinstance(value, str):
        r.errors.append(f"{field} must be text: put it in quotes")


def _check_date(r: Report, field: str, value: object) -> None:
    # YAML turns 2026-11-03 into a date by itself; anything else stays text.
    if is_blank(value):
        r.missing.append(field)
    elif not isinstance(value, dt.date):
        r.errors.append(f"{field} must be a date written as YYYY-MM-DD")


def _check_list(r: Report, field: str, value: object) -> list:
    if value is None:
        return []
    if not isinstance(value, list):
        r.errors.append(f"{field} must be a list (or [] if there are none)")
        return []
    return value


def check(data: dict) -> Report:
    """Check one answer file's content."""
    r = Report()
    _check_keys(r, "top level", data, TOP_KEYS)
    if data.get("scope") is not None and data.get("scope") not in SCOPES:
        r.errors.append(f"scope must be one of: {', '.join(sorted(SCOPES))}")

    _check_choice(r, "letter_type", data.get("letter_type"), LETTER_TYPES)
    sender = data.get("sender")
    if isinstance(sender, list):  # several acceptable ways of writing the sender's name
        if not sender:
            r.missing.append("sender")
        for i, name in enumerate(sender, 1):
            _check_text(r, f"sender[{i}]", name)
    else:
        _check_text(r, "sender", sender)
    _check_choice(r, "sender_kind", data.get("sender_kind"), SENDER_KINDS)
    _check_date(r, "letter_date", data.get("letter_date"))

    for i, ref in enumerate(_check_list(r, "references", data.get("references")), 1):
        where = f"references[{i}]"
        if not isinstance(ref, dict):
            r.errors.append(f"{where} must have label and value")
            continue
        _check_keys(r, where, ref, REFERENCE_KEYS)
        _check_text(r, f"{where}.label", ref.get("label"))
        # Must be text: YAML would turn 0123 into the number 83 and drop leading zeros.
        _check_text(r, f"{where}.value", ref.get("value"))

    for i, amount in enumerate(_check_list(r, "amounts", data.get("amounts")), 1):
        where = f"amounts[{i}]"
        if not isinstance(amount, dict):
            r.errors.append(f"{where} must have amount and category")
            continue
        _check_keys(r, where, amount, AMOUNT_KEYS)
        _check_text(r, f"{where}.amount", amount.get("amount"))
        _check_choice(r, f"{where}.category", amount.get("category"), AMOUNT_CATEGORIES)

    for i, deadline in enumerate(_check_list(r, "deadlines", data.get("deadlines")), 1):
        where = f"deadlines[{i}]"
        if not isinstance(deadline, dict):
            r.errors.append(f"{where} must have kind and its details")
            continue
        _check_keys(r, where, deadline, DEADLINE_KEYS)
        kind = deadline.get("kind")
        _check_choice(r, f"{where}.kind", kind, DEADLINE_KINDS)
        if kind == "fixed_date":
            _check_date(r, f"{where}.date", deadline.get("date"))
            for extra in ("count", "unit", "starts_from"):
                if not is_blank(deadline.get(extra)):
                    r.errors.append(f"{where}.{extra} is only for relative deadlines")
        elif kind == "relative":
            count = deadline.get("count")
            if is_blank(count):
                r.missing.append(f"{where}.count")
            elif isinstance(count, bool) or not isinstance(count, int) or count <= 0:
                r.errors.append(f"{where}.count must be a whole number, e.g. 2")
            _check_choice(r, f"{where}.unit", deadline.get("unit"), UNITS)
            _check_choice(r, f"{where}.starts_from", deadline.get("starts_from"), STARTS_FROM)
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


def is_empty(data: dict) -> bool:
    """True if nothing at all is filled in (every field blank or an empty list)."""
    return all(is_blank(value) or value == [] for key, value in data.items() if key != "scope")


def load(path: Path) -> tuple[dict | None, str | None]:
    """Read one answer file. Returns (content, None) or (None, problem).

    Problems mention only the line number, never the line itself.
    """
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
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
