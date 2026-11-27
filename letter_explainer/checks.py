"""Checks done by plain code rather than the LLM: they are exact and explainable."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

# --- IBANs ---------------------------------------------------------------------

# A German IBAN is "DE" + 20 digits, usually written in groups of four. OCR often
# reads the digit 0 as the letter O, and 1 as I or l, so accept those too.
_GERMAN_IBAN = re.compile(r"\bDE(?:\s?[0-9OoIl]){20}(?![0-9A-Za-z])")
_DIGIT_LOOKALIKES = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1"})


@dataclass
class IbanCheck:
    as_read: str  # exactly as it appears in the text
    iban: str  # cleaned up, in groups of four
    valid: bool  # passes the IBAN checksum
    corrected: bool  # look-alike letters were replaced by digits


def iban_is_valid(iban: str) -> bool:
    """The international IBAN checksum (ISO 13616, "mod 97").

    Move the first four characters to the end, turn letters into numbers
    (A=10 ... Z=35) and divide by 97: a real IBAN leaves a remainder of 1.
    One wrongly read digit always breaks this, so a passing IBAN was read correctly.
    """
    compact = iban.replace(" ", "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", compact):
        return False
    rearranged = compact[4:] + compact[:4]
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


def format_iban(compact: str) -> str:
    return " ".join(compact[i : i + 4] for i in range(0, len(compact), 4))


def find_ibans(text: str) -> list[IbanCheck]:
    """Every German IBAN in the text, with look-alike letters fixed and the checksum tested."""
    checks = []
    for match in _GERMAN_IBAN.finditer(text):
        as_read = match.group(0)
        compact = re.sub(r"\s", "", as_read)
        fixed = "DE" + compact[2:].translate(_DIGIT_LOOKALIKES)
        checks.append(IbanCheck(as_read, format_iban(fixed), iban_is_valid(fixed), fixed != compact))
    return checks


# --- reminders -----------------------------------------------------------------

# Words that mark a payment reminder or enforcement. Matched as parts of words,
# so "Vollstreckung" also finds "Vollstreckungsankündigung".
REMINDER_TERMS = (
    "zahlungserinnerung",
    "mahnung",
    "mahngebühr",
    "mahnbescheid",
    "mahnverfahren",
    "letzte erinnerung",
    "vollstreckung",
    "pfändung",
)
# "Pfändungsschutzkonto" is a normal bank account type, not a threat.
_NOT_A_REMINDER = re.compile(r"pfändungsschutz")


def reminder_terms(text: str) -> list[str]:
    """The reminder or enforcement words found in the letter (empty if none)."""
    lowered = _NOT_A_REMINDER.sub("", " ".join(text.lower().split()))
    return [term for term in REMINDER_TERMS if term in lowered]


# --- dates ---------------------------------------------------------------------


def parse_iso_date(value: str | None) -> dt.date | None:
    """A YYYY-MM-DD string as a date, or None if it is missing or not a real date."""
    try:
        return dt.date.fromisoformat((value or "").strip())
    except ValueError:
        return None
