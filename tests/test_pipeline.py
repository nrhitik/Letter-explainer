from letter_explainer.pipeline import drop_unusable_deadlines
from letter_explainer.schema import Deadline
from tests.fakes import make_analysis


def deadline(kind, date=None, count=None, unit=None):
    return Deadline(quote="q", task="t", kind=kind, date=date, count=count, unit=unit, starts_from="unclear")


def test_time_spans_without_a_number_are_dropped():
    fields = make_analysis().fields.model_copy(
        update={
            "deadlines": [
                deadline("relative", count=2, unit="weeks"),  # kept
                deadline("relative", count=None, unit="weeks"),  # dropped: no number
                deadline("relative", count=1, unit=None),  # dropped: no unit
                deadline("fixed_date", date="2027-01-15"),  # kept
            ]
        }
    )
    kept = drop_unusable_deadlines(fields).deadlines
    assert [(d.kind, d.count, d.date) for d in kept] == [("relative", 2, None), ("fixed_date", None, "2027-01-15")]
