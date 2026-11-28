"""Background from official pages, with stand-ins for the search and the model."""

from types import SimpleNamespace

from letter_explainer import background, extraction
from letter_explainer.knowledge import Hit, Passage
from tests.fakes import make_analysis

PASSAGE = Passage("rb#1", "rb", "https://example.org/rb", "Informationen zur Zahlung", "Säumniszuschlag",
                  "Zahlen Sie nicht rechtzeitig, erhalten Sie einen Festsetzungsbescheid. Der Säumniszuschlag beträgt "
                  "mindestens 8 Euro. Die Bankverbindung finden Sie unten.", "broadcasting_fee")


class FakeKnowledgeBase:
    def __init__(self, passages):
        self.passages = passages

    def search(self, query, k=5, topic=None, method="both"):
        return [Hit(p, 1.0 / (i + 1), 1, i + 1) for i, p in enumerate(self.passages)]


def model_answers(*checks):
    """A stand-in for ollama.chat giving these PassageCheck answers in turn."""
    left = list(checks)

    def chat(**kwargs):
        return SimpleNamespace(message=SimpleNamespace(content=background.PassageCheck(**left.pop(0)).model_dump_json()))

    return chat


def run(monkeypatch, *checks, passages=(PASSAGE,)):
    monkeypatch.setattr(extraction.ollama, "chat", model_answers(*checks))
    return background.explain_background(make_analysis(), FakeKnowledgeBase(list(passages)))


def test_a_point_with_a_real_quote_is_kept(monkeypatch):
    result = run(monkeypatch, {"helps": True, "quote": "Der Säumniszuschlag beträgt mindestens 8 Euro.",
                               "point": "The late payment surcharge (Säumniszuschlag) is at least 8 euros."})
    [point] = result.points
    assert point.passage is PASSAGE and point.quote.startswith("Der Säumniszuschlag") and result.dropped == 0


def test_a_quote_that_is_not_in_the_passage_is_dropped(monkeypatch):
    result = run(monkeypatch, {"helps": True, "quote": "Der Säumniszuschlag beträgt 20 Euro pro Monat.",
                               "point": "The surcharge is 20 euros a month."})
    assert result.points == [] and result.dropped == 1


def test_a_translation_with_a_new_number_is_dropped(monkeypatch):
    result = run(monkeypatch, {"helps": True, "quote": "Der Säumniszuschlag beträgt mindestens 8 Euro.",
                               "point": "The surcharge is at least 8 euros, due within 14 days."})
    assert result.points == [] and result.dropped == 1


def test_passages_that_do_not_help_are_left_out(monkeypatch):
    other = Passage("rb#2", "rb", "u", "Zahlung", "", "Sie können auch überweisen, sagt diese Seite.", "broadcasting_fee")
    result = run(monkeypatch, {"helps": False, "quote": "", "point": ""},
                 {"helps": True, "quote": "Sie können auch überweisen, sagt diese Seite.", "point": "You can also pay by transfer."},
                 passages=(PASSAGE, other))
    assert [p.passage.id for p in result.points] == ["rb#2"]


def test_a_stray_curly_quote_and_the_letter_page_mix_up_are_cleaned(monkeypatch):
    result = run(monkeypatch, {"helps": True, "quote": "Der Säumniszuschlag beträgt mindestens 8 Euro.”",
                               "point": "The letter states that the surcharge is at least 8 euros.”}, 2, {"})
    [point] = result.points
    assert point.point == "The page says that the surcharge is at least 8 euros."


def test_the_letters_german_words_are_searched_too():
    queries = background.queries(make_analysis())
    assert any("Bitte überweisen Sie den offenen Betrag" in q for q in queries)
    assert any(q.startswith("Zahlungserinnerung Mahnung") for q in queries)  # it is a reminder letter
