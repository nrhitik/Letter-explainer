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


def test_results_ask_for_the_state_before_showing_dates():
    at = AppTest.from_function(_results_page_without_state, default_timeout=30).run()
    assert not at.exception
    assert any("Choose your federal state" in i.value for i in at.info)
