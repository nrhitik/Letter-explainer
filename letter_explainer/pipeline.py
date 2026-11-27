"""The whole analysis of one letter: read it, extract the facts, verify them."""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, Sequence

from .checks import IbanCheck, find_ibans, parse_iso_date, reminder_terms
from .config import LLM_MODEL
from .document import Document
from .evidence import QuoteFinder, QuoteMatch
from .extraction import extract_fields
from .reading import read_letter
from .schema import LetterFields


@dataclass
class Evidence:
    field: str  # which fact, e.g. "amounts[0]"
    quote: str  # what the model quoted
    match: QuoteMatch | None  # where it is in the letter, if found

    @property
    def status(self) -> str:
        """exact, close (tiny differences) or not found (unverified)."""
        return self.match.status if self.match else "not found"


@dataclass
class Analysis:
    document: Document
    fields: LetterFields
    evidence: list[Evidence]
    letter_date: dt.date | None  # None if the model's date is not a real date
    reminder_terms: list[str]  # non-empty: treat as a reminder / enforcement letter
    ibans: list[IbanCheck]
    seconds: dict[str, float] = field(default_factory=dict)

    @property
    def is_reminder(self) -> bool:
        return bool(self.reminder_terms)


def quotes(fields: LetterFields) -> Iterator[tuple[str, str]]:
    """(field name, quote) for every fact that carries a quote."""
    yield "sender", fields.sender.quote
    yield "letter_date", fields.letter_date.quote
    for i, item in enumerate(fields.references):
        yield f"references[{i}]", item.quote
    for i, item in enumerate(fields.amounts):
        yield f"amounts[{i}]", item.quote
    for i, item in enumerate(fields.deadlines):
        yield f"deadlines[{i}]", item.quote
    for i, item in enumerate(fields.actions):
        yield f"actions[{i}]", item.quote


def drop_unusable_deadlines(fields: LetterFields) -> LetterFields:
    """Drop "deadlines" that are a time span without a number or unit.

    On the build letters the model sometimes returned such spans for wording
    that is not a deadline at all. No date can be worked out from them, so
    they would only confuse the user.
    """
    usable = [d for d in fields.deadlines if d.kind == "fixed_date" or (d.count and d.unit)]
    return fields.model_copy(update={"deadlines": usable})


def analyze_letter(paths: Sequence[Path], model: str = LLM_MODEL) -> Analysis:
    started = time.perf_counter()
    document = read_letter(paths)
    read_done = time.perf_counter()
    fields = drop_unusable_deadlines(extract_fields(document.text, model))
    extract_done = time.perf_counter()

    finder = QuoteFinder(document)
    evidence = [Evidence(name, quote, finder.locate(quote)) for name, quote in quotes(fields)]

    return Analysis(
        document=document,
        fields=fields,
        evidence=evidence,
        letter_date=parse_iso_date(fields.letter_date.value),
        reminder_terms=reminder_terms(document.text),
        ibans=find_ibans(document.text),
        seconds={"reading": round(read_done - started, 1), "extraction": round(extract_done - read_done, 1)},
    )
