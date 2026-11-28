import pytest
import yaml

from letter_explainer.answers import check, is_empty, load

VALID = """\
letter_type: bank
sender: Beispielbank AG
sender_kind: company
letter_date: 2026-11-03
references:
  - label: Kundennummer
    value: "7781 2345"
amounts:
  - amount: "6,90"
    category: info
deadlines:
  - kind: fixed_date
    date: 2027-01-15
  - kind: relative
    count: 2
    unit: weeks
    starts_from: unclear
action_needed: true
notes: ""
"""


def status_and_errors(text: str):
    report = check(yaml.safe_load(text))
    return report.status(), " | ".join(report.errors)


def test_valid_file_is_ok():
    assert status_and_errors(VALID) == ("ok", "")


def test_sender_may_list_several_acceptable_names():
    several = VALID.replace("sender: Beispielbank AG", "sender:\n  - Beispielbank AG\n  - Beispielbank")
    assert status_and_errors(several) == ("ok", "")
    assert "sender" in check(yaml.safe_load(VALID.replace("sender: Beispielbank AG", "sender: []"))).missing


def test_key_fields_file_needs_no_references():
    key_only = "scope: key_fields\n" + VALID.split("references:")[0] + "amounts: []\ndeadlines: []\naction_needed: false\n"
    assert status_and_errors(key_only) == ("ok", "")
    assert "scope must be one of" in status_and_errors("scope: some\n" + VALID)[1]


def test_empty_files_are_recognised():
    assert is_empty(yaml.safe_load("scope: key_fields\nletter_type:\nsender: ''\namounts: []\nnotes: ''\n"))
    assert not is_empty(yaml.safe_load(VALID))


def test_blank_file_is_not_started():
    blank = "letter_type:\nsender:\nsender_kind:\nletter_date:\nreferences: []\namounts: []\ndeadlines: []\naction_needed:\n"
    assert status_and_errors(blank)[0] == "not started"


def test_partly_filled_file_is_incomplete():
    report = check(yaml.safe_load("letter_type: bank\nsender: X\nsender_kind:\nletter_date:\naction_needed:\n"))
    assert report.status() == "incomplete"
    assert report.missing == ["sender_kind", "letter_date", "action_needed"]


@pytest.mark.parametrize(
    "change, message",
    [
        (("letter_type: bank", "letter_type: bnak"), "letter_type must be one of"),
        (("letter_date: 2026-11-03", "letter_date: 03.11.2026"), "YYYY-MM-DD"),
        (('value: "7781 2345"', "value: 0123"), "put it in quotes"),  # YAML would read 0123 as 83
        (("category: info", "category: paid"), "category must be one of"),
        (("count: 2", "count: two"), "whole number"),
        (("action_needed: true", "action_needed: yes please"), "true or false"),
        (("sender: Beispielbank AG", "sender: Beispielbank AG\nleter_type: bank"), "unknown field 'leter_type'"),
    ],
)
def test_mistakes_are_named_by_field(change, message):
    status, errors = status_and_errors(VALID.replace(*change))
    assert status == "ERROR" and message in errors


def test_letter_text_in_a_broken_line_is_never_shown():
    status, errors = status_and_errors(VALID + "Techniker Krankenkasse: oops\n")
    assert status == "ERROR"
    assert "Techniker" not in errors and "not one of the fields" in errors


def test_unreadable_files_report_only_a_line_number(tmp_path):
    broken = tmp_path / "answers.yaml"
    broken.write_text("letter_type: bank\n  sender: [unclosed\n", encoding="utf-8")
    data, problem = load(broken)
    assert data is None and "line 2" in problem and "unclosed" not in problem

    impossible = tmp_path / "date.yaml"
    impossible.write_text("letter_date: 2026-13-01\n", encoding="utf-8")
    assert "impossible date" in load(impossible)[1]
