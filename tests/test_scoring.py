import datetime as dt
from decimal import Decimal

import pytest

from letter_explainer import scoring
from tests.fakes import make_analysis

# Correct answers for the made-up letter in tests/fakes.py
EXPECTED = {
    "letter_type": "broadcasting_fee",
    "sender": "Beitragsservice (Beispiel)",
    "sender_kind": "public_body",
    "letter_date": dt.date(2026, 11, 20),
    "references": [{"label": "IBAN", "value": "DE89 3704 0044 0532 0130 00"}],  # IBANs are not scored here
    "amounts": [{"amount": "55,08", "category": "pay"}, {"amount": "8,00", "category": "only_if"}],
    "deadlines": [{"kind": "relative", "count": 2, "unit": "weeks", "starts_from": "letter_date"}],
    "action_needed": True,
}


@pytest.mark.parametrize(
    "text, value",
    [("55,08 Euro", "55.08"), ("1.234,56 €", "1234.56"), ("55.08", "55.08"), ("EUR 12", "12.00"), ("1.234 Euro", "1234.00")],
)
def test_parse_amount(text, value):
    assert scoring.parse_amount(text) == Decimal(value)


def test_parse_amount_without_number():
    assert scoring.parse_amount("kein Betrag") is None


def test_sender_names_may_differ_a_little():
    assert scoring.same_sender("Techniker Krankenkasse", "Techniker Krankenkasse (TK)")
    assert scoring.same_sender("Beitragsservice", "ARD ZDF Deutschlandradio Beitragsservice")
    assert not scoring.same_sender("Techniker Krankenkasse", "Beispielbank AG")


def test_any_listed_sender_name_is_accepted():
    expected = {**EXPECTED, "sender": ["Rundfunk Beitragsstelle", "Beitragsservice (Beispiel)"]}
    assert scoring.compare("X", expected, make_analysis()).single["sender"]
    expected = {**EXPECTED, "sender": ["Rundfunk Beitragsstelle"]}
    assert not scoring.compare("X", expected, make_analysis()).single["sender"]


def test_compare_with_the_made_up_letter():
    score = scoring.compare("X", EXPECTED, make_analysis())
    assert all(score.single.values())
    assert (score.references.expected, score.references.predicted) == (0, 0)  # IBAN left out on both sides
    # 55,08 found with the right category; 8,00 missing; the tool's made-up 5,00 counts against precision
    assert (score.amounts.found, score.amounts.expected, score.amounts.predicted) == (1, 2, 2)
    assert (score.amounts.detail_right, score.amounts.detail_total) == (1, 1)
    # key amounts: the one amount to pay is found with the right category
    assert (score.key_amounts.found, score.key_amounts.expected, score.key_amounts.predicted) == (1, 1, 1)
    # "unclear" and "letter_date" both mean "not from receipt": counted as right
    assert (score.deadlines.found, score.deadlines.detail_right) == (1, 1)
    assert score.quotes["not found"] == 1


def test_a_repeated_amount_counts_once():
    expected = {**EXPECTED, "amounts": EXPECTED["amounts"] + [{"amount": "55,08 Euro", "category": "pay"}]}
    score = scoring.compare("X", expected, make_analysis())
    assert score.amounts.expected == 2


def test_a_false_you_pay_counts_against_the_tool():
    # the answer key says 55,08 is only information: the tool's "pay" is wrong
    expected = {**EXPECTED, "amounts": [{"amount": "55,08", "category": "info"}]}
    score = scoring.compare("X", expected, make_analysis())
    assert (score.key_amounts.found, score.key_amounts.expected, score.key_amounts.predicted) == (0, 0, 1)


def test_key_fields_files_score_no_references_and_no_other_amounts():
    expected = {**EXPECTED, "scope": "key_fields", "amounts": [{"amount": "55,08", "category": "pay"}]}
    del expected["references"]
    score = scoring.compare("X", expected, make_analysis())
    assert (score.references.expected, score.references.predicted) == (0, 0)
    assert (score.amounts.expected, score.amounts.predicted) == (0, 0)  # the tool's 5,00 "only_if" is not counted
    assert (score.key_amounts.found, score.key_amounts.expected, score.key_amounts.predicted) == (1, 1, 1)
    assert score.deadlines.found == 1
    failed = scoring.failed("X", expected)
    assert (failed.amounts.expected, failed.key_amounts.expected) == (0, 1)


def test_wrong_single_fields_are_named():
    expected = {**EXPECTED, "letter_type": "bank", "letter_date": dt.date(2026, 11, 21)}
    line = scoring.letter_line(scoring.compare("X", expected, make_analysis()))
    assert "wrong: letter_type, letter_date" in line


def test_several_runs_show_average_lowest_and_highest():
    good = scoring.summarize([scoring.compare("X", EXPECTED, make_analysis())])
    bad = scoring.summarize([scoring.failed("X", EXPECTED)])
    table = scoring.spread_table([good, bad])
    assert "2 runs over the same 1 letters" in table
    assert "Letter type" in table and "50% (0%-100%)" in table  # right in one run, wrong in the other
    assert "Pay/receive correct of the tool's" in table


def test_a_failed_letter_counts_as_all_wrong():
    summary = scoring.summarize([scoring.failed("X", EXPECTED), scoring.compare("Y", EXPECTED, make_analysis())])
    assert summary["failed"] == 1
    assert summary["letter_type"] == {"right": 1, "total": 2}
    assert summary["amounts"]["expected"] == 4 and summary["amounts"]["found"] == 1
    assert summary["key_amounts"]["expected"] == 2 and summary["key_amounts"]["found"] == 1
    assert "Letters scored: 2" in scoring.summary_table(summary)
