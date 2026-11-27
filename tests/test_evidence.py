import numpy as np

from letter_explainer.document import Document, Page, Word
from letter_explainer.evidence import QuoteFinder, draw_highlights, line_boxes


def make_document() -> Document:
    """Two lines of text, like OCR would return them; each word 100 px wide."""
    lines = [
        ("Bitte überweisen Sie den offenen Betrag", (1, 1, 1), 100),
        ("innerhalb von zwei Wochen für Ihr Konto „Plus“.", (1, 1, 2), 200),
    ]
    words = []
    for text, line, y in lines:
        for i, token in enumerate(text.split()):
            words.append(Word(token, 0, (i * 110, y, i * 110 + 100, y + 40), line, 95.0))
    return Document([Page(0, np.zeros((300, 1200, 3), np.uint8), words, "ocr")])


def test_exact_quote_across_a_line_break():
    match = QuoteFinder(make_document()).locate("den offenen Betrag innerhalb von zwei Wochen")
    assert match is not None and match.status == "exact"
    assert [w.text for w in match.words] == ["den", "offenen", "Betrag", "innerhalb", "von", "zwei", "Wochen"]


def test_typographic_quotes_and_case_do_not_matter():
    match = QuoteFinder(make_document()).locate('für ihr konto "Plus".')
    assert match is not None and match.status == "exact"


def test_close_quote_with_a_small_difference():
    match = QuoteFinder(make_document()).locate("innerhalb von zwel Wochen")  # one letter different
    assert match is not None and match.status == "close"
    assert 90 <= match.score < 100
    assert "Wochen" in [w.text for w in match.words]


def test_made_up_quote_is_not_found():
    assert QuoteFinder(make_document()).locate("Der Betrag wird abgebucht.") is None


def test_too_short_quote_is_not_matched():
    assert QuoteFinder(make_document()).locate("de") is None


def test_line_boxes_merge_words_per_line():
    document = make_document()
    match = QuoteFinder(document).locate("offenen Betrag innerhalb von")
    boxes = line_boxes(match.words)
    # "offenen" is word 5 (x 440) and "Betrag" word 6 (ends at x 650); next line: words 1-2
    assert boxes == [(0, (440, 100, 650, 140)), (0, (0, 200, 210, 240))]


def test_draw_highlights_changes_only_the_marked_area():
    image = np.full((100, 100, 3), 255, np.uint8)
    marked = draw_highlights(image, [(40, 40, 60, 60)])
    assert marked.shape == image.shape
    assert not np.array_equal(marked[50, 50], image[50, 50])
    assert np.array_equal(marked[5, 5], image[5, 5])
