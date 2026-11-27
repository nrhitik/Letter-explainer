"""What the LLM must return for a letter, and the instructions it gets.

Every fact carries a "quote": the exact words from the letter it came from.
The quote comes first in each object, so the model finds the passage in the
letter before it states the fact. Later we look the quote up on the page to
highlight it, which lets the user check every fact against the original.
"""

from __future__ import annotations

import json
from typing import Literal, Optional

from pydantic import BaseModel, Field

LetterType = Literal["health_insurance", "broadcasting_fee", "bank", "other"]
SenderKind = Literal["public_body", "company"]
AmountCategory = Literal["pay", "receive", "only_if", "info"]
DeadlineKind = Literal["fixed_date", "relative"]
TimeUnit = Literal["days", "weeks", "months"]
StartsFrom = Literal["receipt", "letter_date", "unclear"]


class Fact(BaseModel):
    quote: str = Field(description="Exact text copied from the letter that shows this fact.")
    value: str = Field(description="The fact itself.")


class Reference(BaseModel):
    quote: str = Field(description="Exact text copied from the letter.")
    label: str = Field(description="The label as written in the letter, e.g. 'Kundennummer'.")
    value: str = Field(description="The number or code exactly as written.")


class Amount(BaseModel):
    quote: str = Field(description="Exact text copied from the letter.")
    amount: str = Field(description="The amount exactly as written, e.g. '55,08 Euro'.")
    category: AmountCategory
    meaning: str = Field(description="What this amount is, in plain English.")


class Deadline(BaseModel):
    quote: str = Field(description="Exact text copied from the letter.")
    task: str = Field(description="What the recipient must do by this deadline, in plain English.")
    kind: DeadlineKind
    date: Optional[str] = Field(description="YYYY-MM-DD for a fixed_date deadline, otherwise null.")
    count: Optional[int] = Field(description="For a relative deadline: the number, e.g. 2 for 'zwei Wochen'. Otherwise null.")
    unit: Optional[TimeUnit] = Field(description="For a relative deadline, otherwise null.")
    starts_from: Optional[StartsFrom] = Field(
        description="For a relative deadline: when the time span starts. Otherwise null."
    )


class LetterFields(BaseModel):
    """Facts extracted from one official German letter.

    The lists have a maximum length ("maxItems" in the JSON schema). Ollama
    enforces it while the model writes, which stops a small model from getting
    stuck repeating list items until it runs out of room (seen on a real letter:
    about 119 "actions" and an unfinished answer).
    """

    sender: Fact
    sender_kind: SenderKind
    letter_type: LetterType
    letter_date: Fact = Field(description="value in YYYY-MM-DD.")
    references: list[Reference] = Field(max_length=10)
    amounts: list[Amount] = Field(max_length=15)
    deadlines: list[Deadline] = Field(max_length=6)
    action_needed: bool
    actions: list[Fact] = Field(max_length=8, description="Each value is one thing the recipient has to do, in plain English.")
    summary: str = Field(description="2 to 4 sentences in plain English.")


SCHEMA = LetterFields.model_json_schema()

SYSTEM_PROMPT = f"""You read official German letters and extract facts for an English-speaking reader.

The letter text comes from OCR and may contain small reading errors.

General rules:
- Use only information written in the letter. Never guess.
- Every "quote" must be copied exactly, character for character, from the letter text: one sentence or less that shows the fact. Never translate, correct or reword a quote.
- Write every explanation (meaning, task, actions, summary) in simple English. German words may appear only inside quotes, or in brackets after the English word, e.g. "late payment surcharge (Säumniszuschlag)".
- Write dates as YYYY-MM-DD.
- If something is not in the letter, use an empty list.
- List each reference, amount, deadline and action only once.

letter_type:
- health_insurance: from a health insurer (Krankenkasse or Krankenversicherung).
- broadcasting_fee: about the Rundfunkbeitrag, usually from the Beitragsservice.
- bank: from a bank or savings bank (Bank, Sparkasse).
- other: anything else.

sender_kind:
- public_body: a public authority or office, a statutory health insurer (every "Krankenkasse"), or the Beitragsservice.
- company: a private company, for example a bank or a private health insurer ("private Krankenversicherung").

amounts: list every amount of money in the letter, written exactly as it appears, each with a category:
- pay: the letter asks the recipient to pay it.
- receive: the recipient will get this money, e.g. a refund.
- only_if: it applies only if something happens, e.g. a surcharge if a payment is late.
- info: any other amount, e.g. old or new prices.

deadlines: list only deadlines for things the recipient has to do. A date that has already passed, or the date a change takes effect, is not a deadline.
- A calendar date: kind "fixed_date" and the date.
- A time span such as "innerhalb von zwei Wochen": kind "relative", date null, count and unit (e.g. 2 and "weeks"), and starts_from:
  - "receipt" if the span starts when the letter is received ("nach Zugang", "nach Erhalt", "nach Bekanntgabe"),
  - "letter_date" if it starts from the date of the letter,
  - "unclear" if the letter does not say.
- Never calculate a date yourself.

action_needed: true if the recipient has to do something. List each action in actions.

Answer with JSON that matches this schema:
{json.dumps(SCHEMA, indent=2)}"""
