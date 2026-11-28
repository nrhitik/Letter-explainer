"""Turn the deadline the LLM found into a real calendar date, in plain code.

The LLM only says what the letter says ("2 weeks from receipt"); it never
calculates. This module does the calculation with the German rules, and
explains every step so the user can check it:

  assumed receipt  An official letter (from a public body) sent by post within
                   Germany counts as received on the 4th day after posting
                   (§ 37 SGB X, § 41 VwVfG, § 122 AO; it was the 3rd day until
                   the end of 2024). We assume the letter was posted on its date.
  counting         The starting day is not counted (§ 187 BGB). A deadline in
                   weeks ends on the same weekday, one in months on the same
                   date; if that month has no such date, on its last day (§ 188 BGB).
  weekends         A deadline ending on a Saturday, Sunday or public holiday of
                   the user's state moves to the next working day (§ 193 BGB,
                   § 26 SGB X, § 31 VwVfG, § 108 AO).

Besides that estimate ("due"), it gives a "safe" date that relies on none of
the generous rules: counted from the letter date, without the 4 extra days and
without moving off weekends. Acting by the safe date is always early enough.

The date the user received the letter, if they give it, is used only for a
span that starts on receipt (then both dates count from it) or whose start the
letter does not say (then only "due" counts from it). A span "from the date of
this letter" always counts from the letter date.

This is a calculation aid, not legal advice.
"""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass, field

import holidays

from .checks import parse_iso_date
from .schema import Deadline

STATES = {
    "BW": "Baden-Württemberg",
    "BY": "Bayern",
    "BE": "Berlin",
    "BB": "Brandenburg",
    "HB": "Bremen",
    "HH": "Hamburg",
    "HE": "Hessen",
    "MV": "Mecklenburg-Vorpommern",
    "NI": "Niedersachsen",
    "NW": "Nordrhein-Westfalen",
    "RP": "Rheinland-Pfalz",
    "SL": "Saarland",
    "SN": "Sachsen",
    "ST": "Sachsen-Anhalt",
    "SH": "Schleswig-Holstein",
    "TH": "Thüringen",
}
ASSUMED_RECEIPT_DAYS = 4  # since 1 January 2025


@dataclass
class DeadlineResult:
    due: dt.date | None  # best estimate of the legal end of the deadline
    safe: dt.date | None  # act by this date and you are certainly in time
    steps: list[str] = field(default_factory=list)  # how it was worked out, in plain English
    problem: str | None = None  # why no date could be worked out


def show(day: dt.date) -> str:
    return f"{day:%a} {day.day} {day:%b %Y}"  # e.g. "Fri 20 Nov 2026"


def add_months(day: dt.date, months: int) -> dt.date:
    """Same date `months` later; the month's last day if that date does not exist (§ 188 Abs. 3 BGB)."""
    years, month_index = divmod(day.month - 1 + months, 12)
    year, month = day.year + years, month_index + 1
    return dt.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def add_period(start: dt.date, count: int, unit: str) -> dt.date:
    """End of a period that starts the day after `start` (§§ 187, 188 BGB)."""
    if unit == "days":
        return start + dt.timedelta(days=count)
    if unit == "weeks":
        return start + dt.timedelta(weeks=count)
    return add_months(start, count)


def next_working_day(day: dt.date, state: str) -> tuple[dt.date, list[str]]:
    """Move off Saturdays, Sundays and public holidays of the state. Returns the day and why it moved."""
    public_holidays = holidays.Germany(subdiv=state)
    reasons = []
    while day.weekday() >= 5 or day in public_holidays:
        reasons.append(f"{show(day)} is {public_holidays.get(day) or 'a ' + f'{day:%A}'}")
        day += dt.timedelta(days=1)
    return day, reasons


def calculate(
    deadline: Deadline,
    letter_date: dt.date | None,
    sender_kind: str,
    state: str,
    received_on: dt.date | None = None,
) -> DeadlineResult:
    """Work out the calendar date of one deadline. `state` is a code from STATES."""
    if state not in STATES:
        raise ValueError(f"Unknown state code: {state}")
    steps: list[str] = []

    if deadline.kind == "fixed_date":
        stated = parse_iso_date(deadline.date)
        if stated is None:
            return DeadlineResult(None, None, steps, "The deadline's date is not a valid date.")
        steps.append(f"The letter gives the date {show(stated)}.")
        due, reasons = next_working_day(stated, state)
        if reasons:
            steps.append(f"{'; '.join(reasons)} in {STATES[state]}, so the law usually moves it to {show(due)}. "
                         "To be safe, act by the date given in the letter.")
        return DeadlineResult(due, stated, steps)

    # Relative deadline: "within <count> <unit> ..."
    if not deadline.count or deadline.count <= 0 or deadline.unit is None:
        return DeadlineResult(None, None, steps, "The letter gives no clear time span.")
    span = f"{deadline.count} {deadline.unit if deadline.count != 1 else deadline.unit.rstrip('s')}"

    # Where the span starts. The date the user received the letter is used only
    # where the span can start then: never for a span "from the date of the letter".
    if deadline.starts_from == "letter_date":
        if letter_date is None:
            return DeadlineResult(None, None, steps, "The time span starts from the letter's date, which was not recognised. Check the date on the letter.")
        start = safe_start = letter_date
        steps.append(f"The {span} start from the letter date, {show(letter_date)}.")
    elif deadline.starts_from == "receipt":
        if received_on is not None:
            start = safe_start = received_on
            steps.append(f"You received the letter on {show(received_on)}.")
        elif letter_date is None:
            return DeadlineResult(None, None, steps, "The letter date is unknown. Enter the date you received the letter.")
        elif sender_kind == "public_body":
            start = letter_date + dt.timedelta(days=ASSUMED_RECEIPT_DAYS)
            safe_start = letter_date
            steps.append(
                f"The letter is dated {show(letter_date)}. Official letters sent by post count as received on the "
                f"4th day after posting (§ 37 SGB X, § 41 VwVfG, § 122 AO): {show(start)}."
            )
        else:
            start = safe_start = letter_date
            steps.append(f"The deadline starts when you received the letter. Without that date, we count from the letter date, {show(letter_date)}; enter your receipt date for a more exact result.")
    else:  # the letter does not say
        if received_on is not None and letter_date is not None:
            start, safe_start = received_on, letter_date
            steps.append(f"The letter does not say when the {span} start. We count from the day you received it, {show(received_on)}; "
                         f"counting from the letter date, {show(letter_date)}, gives the safe date.")
        elif received_on is not None:
            start = safe_start = received_on
            steps.append(f"The letter does not say when the {span} start, and its date was not recognised, so we count from the day you received it, {show(received_on)}.")
        elif letter_date is None:
            return DeadlineResult(None, None, steps, "The letter date is unknown. Enter the date you received the letter.")
        else:
            start = safe_start = letter_date
            steps.append(f"The letter does not say when the {span} start, so to be safe we count from the letter date, {show(letter_date)}.")

    end = add_period(start, deadline.count, deadline.unit)
    steps.append(f"{span} from {show(start)} end on {show(end)} (§§ 187, 188 BGB).")
    due, reasons = next_working_day(end, state)
    if reasons:
        steps.append(f"{'; '.join(reasons)} in {STATES[state]}, so it moves to {show(due)} (§ 193 BGB).")
    safe = min(add_period(safe_start, deadline.count, deadline.unit), due)  # never later than the estimate
    if safe < due:
        steps.append(f"To be on the safe side, act by {show(safe)}.")
    return DeadlineResult(due, safe, steps)


def urgency(action_needed: bool, is_reminder: bool, safe_dates: list[dt.date], today: dt.date) -> str:
    """high, medium or low, as agreed:

    high    a payment reminder or enforcement letter, or a deadline within 7 days (or already past)
    medium  any other deadline, or an action without a deadline
    low     nothing to do
    """
    if is_reminder or any((d - today).days <= 7 for d in safe_dates):
        return "high"
    if action_needed or safe_dates:
        return "medium"
    return "low"
