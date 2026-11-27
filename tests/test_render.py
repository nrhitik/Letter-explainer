import numpy as np

from letter_explainer import render
from tests.fakes import make_analysis


def test_field_labels():
    analysis = make_analysis()
    assert render.field_label(analysis, "amounts[0]") == "Amount: 55,08 Euro"
    assert render.field_label(analysis, "deadlines[0]") == "Deadline: Pay the open amount"
    assert render.field_label(analysis, "sender") == "Sender: Beitragsservice (Beispiel)"


def test_made_up_quote_gets_no_highlight():
    analysis = make_analysis()
    status = {ev.field: ev.status for ev in analysis.evidence}
    assert status["amounts[0]"] == "exact"
    assert status["amounts[1]"] == "not found"  # "Mahngebühr" is not in the letter


def test_highlighting_one_fact_marks_only_its_area():
    analysis = make_analysis()
    blank = analysis.document.pages[0].image
    [only_amount] = render.highlighted_pages(analysis, {"amounts[0]"})
    [everything] = render.highlighted_pages(analysis)
    changed_rows = np.where((only_amount != blank).any(axis=(1, 2)))[0]
    assert 180 <= changed_rows.min() and changed_rows.max() <= 230  # the amount's line, y 190-220
    assert (everything != blank).sum() > (only_amount != blank).sum()
