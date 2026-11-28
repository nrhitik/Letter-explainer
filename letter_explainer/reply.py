"""A short reply to the letter, in German.

The person says what they want (ask for more time, disagree, ...) and can add
a note in English. Almost all of the reply is plain code:

  frame     blanks for their name and address, the sender, today's date, a
            German subject line with the reference numbers they chose,
            "Ihr Schreiben vom ...", greeting and closing
  sentences for each choice, a fixed opening and closing sentence in correct
            German, with a fixed English translation

The local model does one small job: it puts the person's note into formal
German and translates that German back into English, so the person sees what
they would really send. It never sees the letter's facts: with them, a small
model repeated the letter's warnings, mixed up who pays whom, and once even
"confirmed" the debt (seen on a made-up letter). Without a note, the model is
not used at all.

Every number in the model's German is checked against the note: a number that
is not in the note (an invented date or amount) is listed for the person to check.

A draft only: not legal advice.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass
from typing import Sequence

from pydantic import BaseModel, Field

from .config import LLM_MODEL
from .extraction import ask
from .pipeline import Analysis
from .schema import Reference


@dataclass(frozen=True)
class Purpose:
    label: str  # shown to the person, in English
    subject: str  # the German subject line
    subject_english: str
    opening: tuple[str, str]  # (German, English). {vom} / {of} become " vom 20.11.2026" / " of 20.11.2026"
    closing: tuple[str, str]
    needs_note: bool = False  # nothing to say without the person's own words
    opening_to_company: tuple[str, str] | None = None  # a different opening for a company


PURPOSES = {
    "more_time": Purpose(
        "Ask for more time", "Bitte um Fristverlängerung", "Request for more time",
        ("hiermit bitte ich Sie um eine Verlängerung der Frist aus Ihrem Schreiben{vom}.",
         "I hereby ask you to extend the deadline in your letter{of}."),
        ("Für Ihr Verständnis danke ich Ihnen.", "Thank you for your understanding."),
    ),
    "object": Purpose(
        "Disagree with the letter", "Widerspruch", "Objection",
        ("hiermit lege ich gegen Ihr Schreiben{vom} Widerspruch ein.", "I hereby object to your letter{of}."),
        ("Bitte bestätigen Sie mir den Eingang dieses Schreibens.", "Please confirm that you have received this letter."),
        opening_to_company=("hiermit widerspreche ich Ihrem Schreiben{vom}.", "I hereby dispute your letter{of}."),
    ),
    "question": Purpose(
        "Ask a question", "Rückfrage zu Ihrem Schreiben", "Question about your letter",
        ("zu Ihrem Schreiben{vom} habe ich eine Frage.", "I have a question about your letter{of}."),
        ("Für Ihre Antwort danke ich Ihnen im Voraus.", "Thank you in advance for your answer."),
        needs_note=True,
    ),
    "instalments": Purpose(
        "Ask to pay in instalments", "Bitte um Ratenzahlung", "Request to pay in instalments",
        ("hiermit bitte ich Sie, mir zu gestatten, den offenen Betrag aus Ihrem Schreiben{vom} in monatlichen Raten zu zahlen.",
         "I hereby ask you to allow me to pay the open amount from your letter{of} in monthly instalments."),
        ("Bitte teilen Sie mir mit, ob Sie damit einverstanden sind.", "Please let me know whether you agree."),
    ),
    "documents": Purpose(
        "Send the documents they asked for", "Übersendung der angeforderten Unterlagen", "Sending the requested documents",
        ("anbei sende ich Ihnen die mit Ihrem Schreiben{vom} angeforderten Unterlagen.",
         "Please find enclosed the documents you asked for in your letter{of}."),
        ("Für Rückfragen stehe ich Ihnen gern zur Verfügung.", "I am happy to answer any questions."),
    ),
    "other": Purpose(
        "Something else", "Ihr Schreiben", "Your letter",
        ("ich beziehe mich auf Ihr Schreiben{vom}.", "I am writing about your letter{of}."),
        ("Für Ihre Rückmeldung danke ich Ihnen.", "Thank you for getting back to me."),
        needs_note=True,
    ),
}
NO_REASON_YET = ("Eine Begründung reiche ich nach.", "I will send my reasons later.")  # an objection without a note

SYSTEM_PROMPT = """You put a person's note into German, for the middle of a formal letter they are sending to an official sender.

Rules:
- Write as the person ("ich"), to the sender ("Sie"), politely and formally, in plain, correct German.
- Keep every point of the note, including reasons, dates and amounts. Add nothing: no new facts, no legal arguments, no greeting, no closing, no thanks (the letter has its own).
- Then translate your German back into English, close to the German, so the person knows exactly what they are sending."""


class NoteInGerman(BaseModel):
    german: str = Field(description="The note in formal German: what the person says, nothing more.")
    english: str = Field(description="The German above, translated back into English.")


@dataclass(frozen=True)
class ReplyDraft:
    letter: str  # the whole German letter: fill in the [blanks], check it, send it
    english: str  # what the body says, in English
    subject_english: str
    unchecked_numbers: list[str]  # numbers in the model's German that are not in the note


def unchecked_numbers(german: str, allowed_text: str) -> list[str]:
    """Numbers in the German text whose digits do not all appear in the allowed text."""
    allowed = set(re.findall(r"\d+", allowed_text))
    found = re.findall(r"\d(?:[\d.,]*\d)?", german)
    return [n for n in dict.fromkeys(found) if not set(re.findall(r"\d+", n)) <= allowed]


GREETINGS = ("sehr geehrte", "dear ")
CLOSINGS = ("mit freundlichen grüßen", "mit freundlichen gruessen", "yours sincerely", "yours faithfully",
            "kind regards", "best regards", "with kind regards")


def clean(text: str) -> str:
    """Drop a greeting or closing the model added anyway (German or English): the frame has its own."""
    lines = text.strip().splitlines()
    while lines and (not lines[0].strip() or lines[0].strip().lower().startswith(GREETINGS)):
        lines.pop(0)
    for i, line in enumerate(lines):
        if line.strip().lower().startswith(CLOSINGS):
            lines = lines[:i]
            break
    return "\n".join(lines).strip()


def translate_note(note: str, purpose: str, sender_kind: str, model: str = LLM_MODEL) -> NoteInGerman:
    to = "a public body" if sender_kind == "public_body" else "a company"
    message = f'The letter: "{PURPOSES[purpose].label}", to {to}.\n\nThe person\'s note, in English:\n"{note}"'
    answer = ask(model, SYSTEM_PROMPT, message, NoteInGerman)
    return NoteInGerman(german=clean(answer.german), english=clean(answer.english))


def letter_frame(analysis: Analysis, subject: str, references: Sequence[Reference], body: str, today: dt.date) -> str:
    f = analysis.fields
    if references:
        subject += " – " + ", ".join(f"{r.label}: {r.value}" for r in references)
    lines = [
        "[Your first and last name]",
        "[Your street and house number]",
        "[Your postcode and town]",
        "",
        f.sender.value,
        "[The sender's address: see the top of their letter]",
        "",
        f"[Your town], {today:%d.%m.%Y}",
        "",
        f"Betreff: {subject}",
    ]
    if analysis.letter_date:
        lines.append(f"Ihr Schreiben vom {analysis.letter_date:%d.%m.%Y}")
    lines += ["", "Sehr geehrte Damen und Herren,", "", body, "", "Mit freundlichen Grüßen", "", "", "[Your signature]",
              "[Your first and last name]"]
    return "\n".join(lines)


def write_reply(
    analysis: Analysis,
    purpose: str,
    note: str = "",
    references: Sequence[Reference] = (),
    today: dt.date | None = None,
    model: str = LLM_MODEL,
) -> ReplyDraft:
    chosen = PURPOSES[purpose]
    note = note.strip()
    if chosen.needs_note and not note:
        raise ValueError("Please write what you want to say.")
    today = today or dt.date.today()
    f = analysis.fields
    date = f"{analysis.letter_date:%d.%m.%Y}" if analysis.letter_date else None
    opening = chosen.opening_to_company if f.sender_kind == "company" and chosen.opening_to_company else chosen.opening
    german = [opening[0].format(vom=f" vom {date}" if date else "")]
    english = [opening[1].format(of=f" of {date}" if date else "")]
    unchecked: list[str] = []
    if note:
        translated = translate_note(note, purpose, f.sender_kind, model)
        german.append(translated.german)
        english.append(translated.english)
        unchecked = unchecked_numbers(translated.german, note)
    elif purpose == "object":
        german.append(NO_REASON_YET[0])
        english.append(NO_REASON_YET[1])
    german.append(chosen.closing[0])
    english.append(chosen.closing[1])
    letter = letter_frame(analysis, chosen.subject, references, "\n\n".join(german), today)
    return ReplyDraft(letter, "\n\n".join(english), chosen.subject_english, unchecked)


def draft_key(analysis: Analysis, *parts: object) -> str:
    """Identifies a draft: the same letter and the same choices give the same key."""
    text = analysis.fields.model_dump_json() + "|" + "|".join(map(str, parts))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
