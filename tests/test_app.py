"""The Streamlit app, run headless with Streamlit's test runner (no browser, no OCR, no LLM)."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def test_app_starts_and_asks_for_the_state():
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert at.title[0].value == "✉️ Letter Explainer"
    assert at.sidebar.selectbox[0].label.startswith("Your federal state")
    assert at.sidebar.selectbox[0].value is None  # no state chosen for the user


def _results_page():
    import datetime as dt

    import app
    from tests.fakes import make_analysis

    app.show_results(make_analysis(), "TH", None, today=dt.date(2026, 11, 27))


def _results_page_without_state():
    import datetime as dt

    import app
    from tests.fakes import make_analysis

    app.show_results(make_analysis(), None, None, today=dt.date(2026, 11, 27))


def test_results_show_facts_deadline_urgency_and_warnings():
    at = AppTest.from_function(_results_page, default_timeout=30).run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "55,08 Euro" in text and "you pay" in text
    assert "Act by **Fri 4 Dec 2026**" in text  # 2 weeks from the letter date (start unclear)
    assert "not found in the letter" in text  # the made-up "Mahngebühr" is flagged
    assert "checksum correct" in text  # the IBAN passes the checksum
    assert at.error and "Urgent" in at.error[0].value  # a payment reminder
    assert len(at.get("image")) == 1  # the page with highlights


def test_deadlines_can_be_added_to_a_calendar():
    at = AppTest.from_function(_results_page, default_timeout=30).run()
    [choice] = at.multiselect
    assert choice.label == "Deadlines to add" and choice.value == []  # nothing ticked at first
    assert len(at.get("download_button")) == 1
    at = choice.select(0).run()
    assert not at.exception and at.multiselect[0].value == [0]


def _results_page_with_a_stand_in_model():
    import datetime as dt
    from types import SimpleNamespace

    import app
    from letter_explainer import extraction, reply
    from tests.fakes import make_analysis

    def chat(**kwargs):
        body = reply.NoteInGerman(german="Ich bin gerade umgezogen.", english="I have just moved house.")
        return SimpleNamespace(message=SimpleNamespace(content=body.model_dump_json()))

    real_chat = extraction.ollama.chat
    extraction.ollama.chat = chat
    try:
        app.show_results(make_analysis(), "TH", None, today=dt.date(2026, 11, 27))
    finally:
        extraction.ollama.chat = real_chat


def test_a_reply_draft_can_be_written():
    at = AppTest.from_function(_results_page_with_a_stand_in_model, default_timeout=30).run()
    purpose = next(s for s in at.selectbox if s.label == "What do you want to say?")
    assert purpose.value is None  # nothing chosen for the user
    at = purpose.select("more_time").run()
    at = next(t for t in at.text_area if t.label.startswith("What should it say?")).input("I have just moved house.").run()
    at = next(b for b in at.button if b.label == "Write the draft").click().run()
    assert not at.exception
    letter = next(t for t in at.text_area if t.label.startswith("Your letter in German")).value
    assert "Betreff: Bitte um Fristverlängerung" in letter and "Ich bin gerade umgezogen." in letter
    assert any("I have just moved house." in m.value for m in at.markdown)


def _results_page_with_stand_in_background():
    import datetime as dt

    import app
    from letter_explainer.background import Background, SourcedPoint
    from letter_explainer.knowledge import Passage
    from tests.fakes import make_analysis

    passage = Passage("rb#1", "rb", "https://example.org/rb", "Informationen zur Zahlung", "", "…", "broadcasting_fee")
    point = SourcedPoint("The surcharge is at least 8 euros.", "Der Säumniszuschlag beträgt mindestens 8 Euro.", passage)
    real = app.knowledge_base, app.background.explain_background
    app.knowledge_base = lambda: object()
    app.background.explain_background = lambda analysis, kb, model: Background([point], 0, [])
    try:
        app.show_results(make_analysis(), "TH", None, today=dt.date(2026, 11, 27))
    finally:
        app.knowledge_base, app.background.explain_background = real


def test_background_shows_each_point_with_its_source():
    at = AppTest.from_function(_results_page_with_stand_in_background, default_timeout=30).run()
    at = next(b for b in at.button if b.label == "Look up background").click().run()
    assert not at.exception
    text = " ".join(m.value for m in at.markdown)
    assert "The surcharge is at least 8 euros." in text and "Der Säumniszuschlag beträgt mindestens 8 Euro." in text
    assert "[Informationen zur Zahlung](https://example.org/rb)" in text


def test_results_ask_for_the_state_before_showing_dates():
    at = AppTest.from_function(_results_page_without_state, default_timeout=30).run()
    assert not at.exception
    assert any("Choose your federal state" in i.value for i in at.info)
