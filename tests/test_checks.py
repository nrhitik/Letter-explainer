import datetime as dt

from letter_explainer.checks import find_ibans, iban_is_valid, parse_iso_date, reminder_terms

VALID_IBAN = "DE89 3704 0044 0532 0130 00"  # the standard example IBAN, used in documentation


def test_valid_iban_passes_the_checksum():
    assert iban_is_valid(VALID_IBAN)


def test_one_wrong_digit_fails_the_checksum():
    assert not iban_is_valid("DE89 3704 0044 0532 0130 01")


def test_ocr_letter_o_is_fixed_and_then_valid():
    [check] = find_ibans("Bitte zahlen Sie auf IBAN: DE89 37O4 OO44 O532 O13O OO bis Freitag.")
    assert check.iban == VALID_IBAN
    assert check.valid and check.corrected


def test_made_up_sample_iban_fails_the_checksum():
    [check] = find_ibans("IBAN: DE00 9876 5432 1098 7654 32")
    assert not check.valid


def test_text_without_iban():
    assert find_ibans("Kundennummer: 7781 2345") == []


def test_reminder_words_are_found():
    assert reminder_terms("ZAHLUNGSERINNERUNG\nBitte zahlen Sie.") == ["zahlungserinnerung"]
    assert reminder_terms("Ankündigung der Vollstreckung") == ["vollstreckung"]


def test_ordinary_letter_is_not_a_reminder():
    assert reminder_terms("Änderung der Entgelte für Ihr Girokonto") == []


def test_protected_account_is_not_a_seizure():
    assert reminder_terms("Ihr Pfändungsschutzkonto (P-Konto) wurde eingerichtet.") == []


def test_parse_iso_date():
    assert parse_iso_date("2026-11-20") == dt.date(2026, 11, 20)
    assert parse_iso_date("20.11.2026") is None
    assert parse_iso_date("2026-02-30") is None
    assert parse_iso_date(None) is None
