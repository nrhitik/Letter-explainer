"""A made-up, already analysed letter for tests that need an Analysis without OCR or an LLM."""

import datetime as dt

import numpy as np

from letter_explainer.checks import find_ibans, reminder_terms
from letter_explainer.document import Document, Page, Word
from letter_explainer.evidence import QuoteFinder
from letter_explainer.pipeline import Analysis, Evidence, quotes
from letter_explainer.schema import Amount, Deadline, Fact, LetterFields

LINES = [
    ("Beitragsservice (Beispiel)", (1, 1, 1)),
    ("Datum: 20.11.2026", (2, 1, 1)),
    ("Zahlungserinnerung", (3, 1, 1)),
    ("Der Rundfunkbeitrag ist in Höhe von 55,08 Euro noch offen.", (4, 1, 1)),
    ("Bitte überweisen Sie den offenen Betrag innerhalb von zwei Wochen.", (4, 1, 2)),
    ("IBAN: DE89 3704 0044 0532 0130 00", (5, 1, 1)),
]


def make_analysis() -> Analysis:
    words, y = [], 40
    for text, line in LINES:
        x = 40
        for token in text.split():
            words.append(Word(token, 0, (x, y, x + 80, y + 30), line, 95.0))
            x += 90
        y += 50
    document = Document([Page(0, np.full((380, 1100, 3), 255, np.uint8), words, "ocr")])

    fields = LetterFields(
        sender=Fact(quote="Beitragsservice (Beispiel)", value="Beitragsservice (Beispiel)"),
        sender_kind="public_body",
        letter_type="broadcasting_fee",
        letter_date=Fact(quote="Datum: 20.11.2026", value="2026-11-20"),
        references=[],
        amounts=[
            Amount(quote="in Höhe von 55,08 Euro", amount="55,08 Euro", category="pay", meaning="The open fee."),
            Amount(quote="Mahngebühr 5,00 Euro", amount="5,00 Euro", category="only_if", meaning="Made up by the model."),
        ],
        deadlines=[
            Deadline(quote="innerhalb von zwei Wochen", task="Pay the open amount", kind="relative",
                     date=None, count=2, unit="weeks", starts_from="unclear"),
        ],
        action_needed=True,
        actions=[Fact(quote="Bitte überweisen Sie den offenen Betrag", value="Pay the open amount.")],
        summary="A payment reminder for the broadcasting fee.",
    )
    finder = QuoteFinder(document)
    return Analysis(
        document=document,
        fields=fields,
        evidence=[Evidence(name, quote, finder.locate(quote)) for name, quote in quotes(fields)],
        letter_date=dt.date(2026, 11, 20),
        reminder_terms=reminder_terms(document.text),
        ibans=find_ibans(document.text),
        seconds={"reading": 1.0, "extraction": 2.0},
    )
