import numpy as np
import pytest

from letter_explainer.document import Document, Page, Word, clean_word_text


@pytest.mark.parametrize(
    "raw, clean",
    [
        ("BV­2026­448812", "BV-2026-448812"),  # soft hyphens from a PDF
        ("AG ꞏ Hauptstraße", "AG · Hauptstraße"),  # look-alike middle dot
        ("ﬁnden", "finden"),  # "fi" ligature
        ("  55,08 ", "55,08"),  # stray and non-breaking spaces
        ("Größe", "Größe"),  # umlauts and ß stay untouched
    ],
)
def test_clean_word_text(raw, clean):
    assert clean_word_text(raw) == clean


def word(text, page, line):
    return Word(text=text, page=page, box=(0, 0, 10, 10), line=line, confidence=90.0)


def make_document() -> Document:
    blank = np.zeros((10, 10, 3), np.uint8)
    first = Page(0, blank, [word("Sehr", 0, (1, 1, 1)), word("geehrter", 0, (1, 1, 1)), word("Herr", 0, (1, 1, 2)), word("Betrag", 0, (2, 1, 1))], "ocr")
    second = Page(1, blank, [word("Seite", 1, (1, 1, 1)), word("2", 1, (1, 1, 1))], "ocr")
    return Document([first, second])


def test_text_joins_words_lines_blocks_and_pages():
    assert make_document().text == "Sehr geehrter\nHerr\n\nBetrag\n\nSeite 2"


def test_every_span_points_at_its_word():
    document = make_document()
    for start, end, w in document.spans:
        assert document.text[start:end] == w.text


def test_words_in_range_finds_the_words_of_a_passage():
    document = make_document()
    start = document.text.index("geehrter")
    end = document.text.index("Herr") + len("Herr")
    assert [w.text for w in document.words_in_range(start, end)] == ["geehrter", "Herr"]


def test_empty_document():
    assert Document([]).text == ""
