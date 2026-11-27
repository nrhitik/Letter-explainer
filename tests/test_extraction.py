"""Extraction tests with a stand-in for Ollama, so they run without a model."""

from types import SimpleNamespace

import pytest

from letter_explainer import extraction
from letter_explainer.schema import Fact, LetterFields


def fake_fields() -> LetterFields:
    return LetterFields(
        sender=Fact(quote="Beitragsservice (Beispiel)", value="Beitragsservice (Beispiel)"),
        sender_kind="public_body",
        letter_type="broadcasting_fee",
        letter_date=Fact(quote="Datum: 20.11.2026", value="2026-11-20"),
        references=[],
        amounts=[],
        deadlines=[],
        action_needed=False,
        actions=[],
        summary="A test.",
    )


def answer_with(content: str):
    """A stand-in for ollama.chat that always returns `content`, and records the call."""
    calls = []

    def chat(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(message=SimpleNamespace(content=content))

    return chat, calls


def test_lists_have_a_maximum_length_in_the_schema():
    # Ollama enforces maxItems while the model writes: no endless lists
    properties = extraction.SCHEMA["properties"]
    for name in ("references", "amounts", "deadlines", "actions"):
        assert properties[name]["maxItems"] > 0


def test_context_size_grows_with_the_letter():
    assert extraction.context_size(3_000) == 8192
    assert extraction.context_size(30_000) == 16384
    assert extraction.context_size(500_000) == 32768  # never more than the largest


def test_extract_fields_parses_the_answer(monkeypatch):
    chat, calls = answer_with(fake_fields().model_dump_json())
    monkeypatch.setattr(extraction.ollama, "chat", chat)
    fields = extraction.extract_fields("Brieftext", model="test-model")
    assert fields.letter_type == "broadcasting_fee"
    [call] = calls
    assert call["model"] == "test-model"
    assert call["options"]["temperature"] == 0
    assert "Brieftext" in call["messages"][1]["content"]


def test_unusable_answer_raises_a_clear_error(monkeypatch):
    chat, _ = answer_with('{"sender": "only half an answer"}')
    monkeypatch.setattr(extraction.ollama, "chat", chat)
    with pytest.raises(extraction.ExtractionError):
        extraction.extract_fields("Brieftext")


def test_ollama_not_running_raises_a_clear_error(monkeypatch):
    def chat(**kwargs):
        raise ConnectionError("refused")

    monkeypatch.setattr(extraction.ollama, "chat", chat)
    with pytest.raises(extraction.ExtractionError, match="Ollama"):
        extraction.extract_fields("Brieftext")
