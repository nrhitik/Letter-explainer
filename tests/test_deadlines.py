import datetime as dt

import pytest

from letter_explainer.deadlines import add_months, calculate, urgency
from letter_explainer.schema import Deadline

D = dt.date
FRI_20_NOV_2026 = D(2026, 11, 20)


def relative(count, unit, starts_from):
    return Deadline(quote="q", task="t", kind="relative", date=None, count=count, unit=unit, starts_from=starts_from)


def fixed(date):
    return Deadline(quote="q", task="t", kind="fixed_date", date=date, count=None, unit=None, starts_from=None)


# --- counting ------------------------------------------------------------------


def test_weeks_from_receipt_for_an_official_letter():
    # dated Fri 20 Nov -> counts as received Tue 24 Nov (4th day) -> 2 weeks later Tue 8 Dec
    result = calculate(relative(2, "weeks", "receipt"), FRI_20_NOV_2026, "public_body", "TH")
    assert result.due == D(2026, 12, 8)
    assert result.safe == D(2026, 12, 4)  # from the letter date, without the 4 days
    assert any("4th day" in step for step in result.steps)


def test_days_are_counted_from_the_day_after():
    result = calculate(relative(10, "days", "letter_date"), D(2026, 11, 2), "public_body", "TH")
    assert result.due == D(2026, 11, 12)


def test_month_without_matching_day_ends_on_its_last_day():
    assert add_months(D(2027, 1, 31), 1) == D(2027, 2, 28)
    assert add_months(D(2028, 1, 31), 1) == D(2028, 2, 29)  # leap year
    assert add_months(D(2026, 11, 30), 3) == D(2027, 2, 28)  # across the new year


def test_month_deadline_ending_on_a_sunday_moves_to_monday():
    # 31 Jan + 1 month -> 28 Feb 2027, a Sunday -> Monday 1 March
    result = calculate(relative(1, "months", "letter_date"), D(2027, 1, 31), "public_body", "TH")
    assert result.due == D(2027, 3, 1)
    assert result.safe == D(2027, 2, 28)


# --- holidays depend on the state ------------------------------------------------


def test_weltkindertag_is_a_holiday_in_thueringen_only():
    in_thueringen = calculate(fixed("2027-09-20"), None, "public_body", "TH")
    in_bayern = calculate(fixed("2027-09-20"), None, "public_body", "BY")
    assert in_thueringen.due == D(2027, 9, 21)  # Monday 20 Sept is Weltkindertag in Thüringen
    assert in_bayern.due == D(2027, 9, 20)
    assert in_thueringen.safe == D(2027, 9, 20)  # safe: the date printed in the letter


def test_christmas_and_the_weekend_after_it():
    # Fri 25 Dec 2026 (holiday), Sat 26 (holiday), Sun 27 -> Mon 28 Dec
    result = calculate(fixed("2026-12-25"), None, "company", "TH")
    assert result.due == D(2026, 12, 28)


# --- where the deadline starts --------------------------------------------------


def test_unclear_start_counts_from_the_letter_date():
    result = calculate(relative(2, "weeks", "unclear"), FRI_20_NOV_2026, "public_body", "TH")
    assert result.due == D(2026, 12, 4)
    assert any("does not say" in step for step in result.steps)


def test_company_letters_get_no_assumed_receipt_days():
    result = calculate(relative(2, "weeks", "receipt"), FRI_20_NOV_2026, "company", "TH")
    assert result.due == D(2026, 12, 4)
    assert any("enter your receipt date" in step for step in result.steps)


def test_the_users_receipt_date_wins():
    result = calculate(relative(2, "weeks", "receipt"), FRI_20_NOV_2026, "public_body", "TH", received_on=D(2026, 11, 26))
    assert result.due == D(2026, 12, 10)
    assert result.safe == D(2026, 12, 10)


def test_a_span_from_the_letter_date_ignores_the_receipt_date():
    # "within 2 weeks of the date of this letter": receiving it later changes nothing
    result = calculate(relative(2, "weeks", "letter_date"), FRI_20_NOV_2026, "public_body", "TH", received_on=D(2026, 11, 26))
    assert result.due == D(2026, 12, 4)
    assert result.safe == D(2026, 12, 4)


def test_unclear_start_with_a_receipt_date_gives_both_dates():
    result = calculate(relative(2, "weeks", "unclear"), FRI_20_NOV_2026, "public_body", "TH", received_on=D(2026, 11, 26))
    assert result.due == D(2026, 12, 10)  # from the day it was received
    assert result.safe == D(2026, 12, 4)  # from the letter date
    assert any("does not say" in step for step in result.steps)


def test_a_span_from_an_unrecognised_letter_date_is_not_guessed():
    result = calculate(relative(2, "weeks", "letter_date"), None, "company", "TH", received_on=D(2026, 11, 26))
    assert result.due is None and "letter's date" in result.problem


# --- problems --------------------------------------------------------------------


def test_relative_deadline_without_any_date():
    result = calculate(relative(2, "weeks", "receipt"), None, "public_body", "TH")
    assert result.due is None and "receive" in result.problem


def test_invalid_fixed_date():
    assert calculate(fixed("15.01.2027"), None, "company", "TH").problem is not None


def test_relative_deadline_without_a_span():
    assert calculate(relative(None, None, "receipt"), FRI_20_NOV_2026, "company", "TH").problem is not None


def test_unknown_state_is_refused():
    with pytest.raises(ValueError):
        calculate(fixed("2027-01-15"), None, "company", "XX")


# --- urgency ---------------------------------------------------------------------

TODAY = D(2026, 11, 27)


@pytest.mark.parametrize(
    "action, reminder, dates, expected",
    [
        (True, True, [], "high"),  # reminder letter
        (True, False, [D(2026, 12, 3)], "high"),  # 6 days left
        (True, False, [D(2026, 11, 20)], "high"),  # already past
        (True, False, [D(2027, 1, 15)], "medium"),
        (True, False, [], "medium"),  # something to do, no date
        (False, False, [], "low"),
    ],
)
def test_urgency(action, reminder, dates, expected):
    assert urgency(action, reminder, dates, TODAY) == expected
