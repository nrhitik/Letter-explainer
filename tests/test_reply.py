"""Reply drafts, with a stand-in for the model."""

import datetime as dt
from types import SimpleNamespace

import pytest

from letter_explainer import extraction, reply
from letter_explainer.schema import Reference
from tests.fakes import make_analysis

TODAY = dt.date(2026, 11, 28)


def model_writes(german: str, english: str = "I lost my job last month."):
    """A stand-in for ollama.chat that always gives this translation, and records the calls."""
    calls = []

    def chat(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(message=SimpleNamespace(content=reply.NoteInGerman(german=german, english=english).model_dump_json()))

    return chat, calls


def test_without_a_note_the_reply_is_plain_code_only(monkeypatch):
    chat, calls = model_writes("unused")
    monkeypatch.setattr(extraction.ollama, "chat", chat)
    reference = Reference(quote="q", label="Beitragsnummer", value="123 456 789")
    draft = reply.write_reply(make_analysis(), "more_time", references=[reference], today=TODAY)
    assert calls == []  # the model was not needed
    letter = draft.letter
    assert letter.startswith("[Your first and last name]")
    assert "Beitragsservice (Beispiel)" in letter and "[Your town], 28.11.2026" in letter
    assert "Betreff: Bitte um Fristverlängerung – Beitragsnummer: 123 456 789\nIhr Schreiben vom 20.11.2026" in letter
    assert ("Sehr geehrte Damen und Herren,\n\nhiermit bitte ich Sie um eine Verlängerung der Frist aus Ihrem Schreiben "
            "vom 20.11.2026.\n\nFür Ihr Verständnis danke ich Ihnen.\n\nMit freundlichen Grüßen") in letter
    assert draft.english.startswith("I hereby ask you to extend the deadline in your letter of 20.11.2026.")


def test_the_model_only_translates_the_note(monkeypatch):
    chat, calls = model_writes("Ich habe letzten Monat meine Arbeit verloren. Ich kann 20 Euro im Monat zahlen.")
    monkeypatch.setattr(extraction.ollama, "chat", chat)
    draft = reply.write_reply(make_analysis(), "instalments", note="I lost my job. I can pay 20 euros a month.", today=TODAY)
    prompt = calls[0]["messages"][1]["content"]
    assert "I lost my job" in prompt and "55,08" not in prompt  # the note, but none of the letter's facts
    assert ("in monatlichen Raten zu zahlen.\n\nIch habe letzten Monat meine Arbeit verloren. Ich kann 20 Euro im Monat "
            "zahlen.\n\nBitte teilen Sie mir mit") in draft.letter
    assert "I lost my job last month." in draft.english and draft.unchecked_numbers == []


def test_numbers_that_are_not_in_the_note_are_flagged(monkeypatch):
    chat, _ = model_writes("Ich kann 20 Euro im Monat ab dem 15.01.2027 zahlen, gemäß § 37 SGB X.")
    monkeypatch.setattr(extraction.ollama, "chat", chat)
    draft = reply.write_reply(make_analysis(), "instalments", note="I can pay 20 euros a month.", today=TODAY)
    assert draft.unchecked_numbers == ["15.01.2027", "37"]


def test_an_objection_to_a_company_and_without_reasons(monkeypatch):
    analysis = make_analysis()
    analysis.fields = analysis.fields.model_copy(update={"sender_kind": "company"})
    letter = reply.write_reply(analysis, "object", today=TODAY).letter
    assert "hiermit widerspreche ich Ihrem Schreiben vom 20.11.2026." in letter
    assert "Eine Begründung reiche ich nach." in letter
    public = reply.write_reply(make_analysis(), "object", today=TODAY).letter
    assert "hiermit lege ich gegen Ihr Schreiben vom 20.11.2026 Widerspruch ein." in public


def test_a_greeting_or_closing_from_the_model_is_dropped(monkeypatch):
    chat, _ = model_writes("Sehr geehrte Damen und Herren,\n\nwarum ist der Betrag so hoch?\n\nMit freundlichen Grüßen\nMax",
                           "Dear Sir or Madam,\nWhy is the amount so high?\nKind regards")
    monkeypatch.setattr(extraction.ollama, "chat", chat)
    draft = reply.write_reply(make_analysis(), "question", note="Why is it so high?", today=TODAY)
    assert draft.letter.count("Sehr geehrte") == 1 and draft.letter.count("Mit freundlichen Grüßen") == 1
    assert "Max" not in draft.letter
    assert "Dear" not in draft.english and "Kind regards" not in draft.english


def test_a_question_needs_the_persons_own_words():
    with pytest.raises(ValueError):
        reply.write_reply(make_analysis(), "question", note="  ", today=TODAY)
