import datetime as dt

from letter_explainer import deadlines, ics
from tests.fakes import make_analysis

NOW = dt.datetime(2026, 11, 28, 12, 0, tzinfo=dt.timezone.utc)


def entry(**changes):
    values = {"date": dt.date(2026, 12, 4), "title": "Deadline: Pay the open amount", "description": "Act by Fri 4 Dec 2026.", "key": "k"}
    return ics.CalendarEntry(**{**values, **changes})


def unfold(data: bytes) -> list[str]:
    return data.decode("utf-8").replace("\r\n ", "").split("\r\n")


def test_an_all_day_event_with_two_reminders():
    lines = unfold(ics.calendar_file([entry()], now=NOW))
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-2] == "END:VCALENDAR" and lines[-1] == ""
    assert "DTSTART;VALUE=DATE:20261204" in lines and "DTEND;VALUE=DATE:20261205" in lines
    assert "DTSTAMP:20261128T120000Z" in lines
    # 9:00 three days before and the day before the all-day event (which starts at midnight)
    assert [line for line in lines if line.startswith("TRIGGER")] == ["TRIGGER:-P2DT15H", "TRIGGER:-PT15H"]


def test_every_line_ends_with_crlf_and_fits_75_bytes():
    long_text = "Frist für die Rückmeldung zur Familienversicherung, äöü ß " * 10
    data = ics.calendar_file([entry(description=long_text)], now=NOW)
    raw_lines = data.split(b"\r\n")
    assert all(len(line) <= 75 for line in raw_lines)
    assert b"\n" not in data.replace(b"\r\n", b"")  # no bare line breaks
    assert f"DESCRIPTION:{ics.escape(long_text)}" in unfold(data)  # folding loses nothing, umlauts stay whole


def test_special_characters_are_escaped():
    lines = unfold(ics.calendar_file([entry(title="Pay; then reply, by post\nor online")], now=NOW))
    assert "SUMMARY:Pay\\; then reply\\, by post\\nor online" in lines


def test_the_same_deadline_always_gets_the_same_id():
    def uid(key):
        return next(line for line in unfold(ics.calendar_file([entry(key=key)], now=NOW)) if line.startswith("UID:"))

    assert uid("a") == uid("a") and uid("a") != uid("b")


def test_entries_from_the_made_up_letter():
    analysis = make_analysis()
    results = [deadlines.calculate(d, analysis.letter_date, "public_body", "TH") for d in analysis.fields.deadlines]
    [made] = ics.entries(analysis, results, [0])
    assert made.date == dt.date(2026, 12, 4)  # the safe date: 2 weeks from the letter date
    assert made.title == "Deadline: Pay the open amount (Beitragsservice (Beispiel))"
    assert "Act by Fri 4 Dec 2026" in made.description
    assert 'The letter says: "innerhalb von zwei Wochen"' in made.description
    assert "Letter from Beitragsservice (Beispiel), dated 20.11.2026" in made.description
    assert ics.entries(analysis, results, []) == []  # nothing chosen, nothing in the file
