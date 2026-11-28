"""Deadlines as a calendar file (.ics) that phones, Outlook, Apple and Google Calendar can import.

The format is iCalendar (RFC 5545): plain text, so no extra library is needed.
Each deadline becomes an all-day event on its "safe" date (acting by then is
always early enough), with two reminders at 9:00: three days before and the day
before. Its description says how the date was worked out and quotes the letter.

The file is made on this computer. But if the calendar it is imported into
syncs online (Google, Outlook, iCloud), the event text goes there too, which is
why the app says so next to the download button.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass
from typing import Sequence

from . import deadlines
from .pipeline import Analysis

PRODUCT_ID = "-//Letter Explainer//Deadlines//EN"
REMINDERS = (3, 1)  # days before the event, each at 9:00


@dataclass(frozen=True)
class CalendarEntry:
    date: dt.date  # the day of the event
    title: str
    description: str
    key: str  # the same letter and deadline always give the same key, so importing again updates the event


def escape(text: str) -> str:
    """Backslash, semicolon, comma and line breaks must be escaped in iCalendar text."""
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def fold(line: str) -> str:
    """Lines may be at most 75 bytes: longer ones continue on the next line after a space.

    Never splits inside a character (umlauts take two bytes in UTF-8).
    """
    parts, current = [], b""
    for char in line:
        encoded = char.encode("utf-8")
        room = 75 if not parts else 74  # a continuation line starts with the extra space
        if len(current) + len(encoded) > room:
            parts.append(current.decode("utf-8"))
            current = b""
        current += encoded
    parts.append(current.decode("utf-8"))
    return "\r\n ".join(parts)


def _before(days: int) -> str:
    """Reminder time, counted back from the start of the all-day event (midnight): 9:00, `days` days before."""
    whole_days = days - 1  # 15 hours before midnight is 9:00 the day before
    return f"-P{whole_days}DT15H" if whole_days else "-PT15H"


def calendar_file(entries: Sequence[CalendarEntry], now: dt.datetime | None = None) -> bytes:
    stamp = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODUCT_ID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    for entry in entries:
        uid = hashlib.sha256(entry.key.encode("utf-8")).hexdigest()[:32] + "@letter-explainer"
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{entry.date:%Y%m%d}",
            f"DTEND;VALUE=DATE:{entry.date + dt.timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{escape(entry.title)}",
            f"DESCRIPTION:{escape(entry.description)}",
            "TRANSP:TRANSPARENT",  # shows as free time: a deadline is not a meeting
        ]
        for days in REMINDERS:
            when = "tomorrow" if days == 1 else f"in {days} days"
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{escape(f'{entry.title} ({when})')}",
                      f"TRIGGER:{_before(days)}", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return ("\r\n".join(fold(line) for line in lines) + "\r\n").encode("utf-8")


def entries(analysis: Analysis, results: Sequence[deadlines.DeadlineResult], chosen: Sequence[int]) -> list[CalendarEntry]:
    """Calendar entries for the chosen deadlines (by position) that have a worked-out date."""
    f = analysis.fields
    letter = f"Letter from {f.sender.value}" + (f", dated {analysis.letter_date:%d.%m.%Y}" if analysis.letter_date else "")
    made = []
    for i in chosen:
        deadline, result = f.deadlines[i], results[i]
        if result.safe is None:
            continue
        text = [f"{letter}.", f"Act by {deadlines.show(result.safe)}."]
        if result.due and result.due != result.safe:
            text.append(f"The legal deadline is probably {deadlines.show(result.due)}.")
        text += ["", "How this was worked out:"] + [f"- {step}" for step in result.steps]
        text += ["", f'The letter says: "{deadline.quote}"', "",
                 "Worked out by Letter Explainer, which can make mistakes. Check it against the letter."]
        key = "|".join(str(part) for part in (f.sender.value, analysis.letter_date, deadline.quote, deadline.kind,
                                               deadline.date, deadline.count, deadline.unit))
        task = deadline.task.strip()
        title = f"Deadline: {task[:1].upper() + task[1:]} ({f.sender.value})"  # who it is from, at a glance
        made.append(CalendarEntry(result.safe, title, "\n".join(text), key))
    return made
