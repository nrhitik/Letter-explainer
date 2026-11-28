"""Search over background pages, with a stand-in for the embedding model."""

import numpy as np

from letter_explainer import knowledge
from letter_explainer.knowledge import BM25, KnowledgeBase, Passage, passages_of, short_title, tokens


def page(page_id, topic, sections, url="https://example.org/x", title="Beispielseite"):
    return {"id": page_id, "url": url, "topic": topic, "title": title, "sections": sections}


def test_pages_are_cut_into_passages_of_limited_length():
    long_paragraph = " ".join(f"Satz {i} über den Rundfunkbeitrag." for i in range(120))  # ~480 words
    passages = passages_of(page("p", "any", [
        {"heading": "Lang", "text": long_paragraph},
        {"heading": "Kurz", "text": "Veranstaltungen Musterbriefe"},  # a leftover link list: dropped
    ]))
    assert len(passages) >= 3 and all(len(p.text.split()) <= knowledge.MAX_WORDS for p in passages)
    assert {p.heading for p in passages} == {"Lang"} and passages[0].id == "p#1"


def test_law_titles_are_shortened():
    law = page("law", "deadlines", [], url="https://www.gesetze-im-internet.de/sgb_5/__10.html",
               title="Sozialgesetzbuch (SGB) Fünftes Buch (V) - Gesetzliche Krankenversicherung § 10 Familienversicherung")
    assert short_title(law) == "§ 10 Familienversicherung (SGB V)"


def test_keywords_rank_the_passage_with_the_rare_word_first():
    docs = [tokens("Der Säumniszuschlag beträgt mindestens 8 Euro."), tokens("Der Beitrag beträgt 18,36 Euro."),
            tokens("Sie können den Beitrag überweisen.")]
    scores = BM25(docs).scores(tokens("Wie hoch ist der Säumniszuschlag?"))
    assert scores.argmax() == 0 and scores[2] == 0


def test_search_merges_both_rankings_and_leaves_out_other_letter_types(monkeypatch):
    passages = [
        Passage("rb#1", "rb", "u", "Rundfunk", "", "Säumniszuschlag beim Rundfunkbeitrag", "broadcasting_fee"),
        Passage("kk#1", "kk", "u", "Krankenkasse", "", "Säumniszuschlag bei der Krankenkasse", "health_insurance"),
        Passage("law#1", "law", "u", "§ 193 BGB", "", "Sonntag und Feiertag", "deadlines"),
    ]
    vectors = np.eye(3, dtype=np.float32)
    # the stand-in "meaning" model: every query points the same way as the health insurance passage
    monkeypatch.setattr(knowledge, "embed", lambda texts, model=None: np.array([[0, 1, 0]], dtype=np.float32))
    kb = KnowledgeBase(passages, vectors)
    found = [hit.passage.id for hit in kb.search("Säumniszuschlag", k=3, topic="broadcasting_fee")]
    assert "kk#1" not in found  # another letter type
    assert found[0] == "rb#1" and "law#1" in found  # deadline rules fit every letter
    assert kb.search("Säumniszuschlag", k=1, topic="health_insurance")[0].passage.id == "kk#1"
