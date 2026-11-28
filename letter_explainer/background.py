"""Background from official pages for one letter: the "augmented generation" in RAG.

1. Search the background pages (knowledge.py) with what the letter is about:
   its summary, the actions it asks for, and, for reminders, the reminder words.
2. Show the model the best passages one at a time. For each it says whether the
   passage helps with this letter and, if so, copies its most important sentence
   and says in simple English what that means for the reader.
3. Check in plain code that the copied sentence really is in that passage. A
   point that fails is dropped: the reader only sees points with a real source.

One passage at a time, because asking for all points in one answer was too much
for the small model: it ended its texts with ” instead of " and then kept
writing until Ollama stopped it (seen on a made-up letter).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pydantic import BaseModel, Field
from rapidfuzz import fuzz

from .config import LLM_MODEL
from .extraction import ExtractionError, ask
from .knowledge import Hit, KnowledgeBase, Passage
from .pipeline import Analysis

PASSAGES = 5  # how many passages the model looks at
PER_PAGE = 2  # at most this many of them from one page
MAX_POINTS = 4
MIN_QUOTE = 15  # characters: shorter "quotes" prove nothing
MIN_SCORE = 90  # how closely the quote must match the passage (0-100)

SYSTEM_PROMPT = """You help an English-speaking reader understand an official German letter.

You get what the letter is about and one passage from an official or consumer-advice page.
Decide whether the passage helps the reader with this letter, for example: what happens if they do not act, rights and options they have (objection, exemption, instalments, getting a direct debit back, switching insurer), or the rule behind a date. A passage that is only loosely related does not help.

If it helps:
- quote: copy the one sentence of the passage that matters most for this letter, exactly, character for character, in German.
- point: translate that sentence into simple English. Translate only: add nothing, leave nothing out, no explanation of your own. Put a German term in brackets after its English meaning, e.g. "an assessment notice (Festsetzungsbescheid)".
If it does not help, leave quote and point empty."""


class PassageCheck(BaseModel):
    # Ollama enforces the length limits while the model writes.
    helps: bool = Field(description="true if the passage helps the reader with this letter")
    quote: str = Field(max_length=300, description="The most important sentence of the passage, copied exactly. Empty if it does not help.")
    point: str = Field(max_length=400, description="That sentence translated into simple English, nothing added. Empty if it does not help.")


@dataclass(frozen=True)
class SourcedPoint:
    point: str
    quote: str
    passage: Passage


@dataclass(frozen=True)
class Background:
    points: list[SourcedPoint]  # only points whose quote was found in their passage
    dropped: int  # passages the model said help, but whose quote did not check out (or whose answer was unusable)
    searched: list[Hit]  # the passages the model looked at


def queries(analysis: Analysis) -> list[str]:
    """What to search for: the summary, each action, the letter's own German words, and for a reminder letter its reminder words.

    The German quotes matter: for a made-up letter about family insurance, the English summary alone
    did not find the law on family insurance; the letter's own words ("Familienversicherung") are the
    best keywords for German pages.
    """
    f = analysis.fields
    found = [f.summary] + [action.value for action in f.actions[:3]]
    german = " ".join(dict.fromkeys(item.quote for item in [*f.actions, *f.deadlines, *f.amounts] if item.quote))
    found.append(german[:600])
    if analysis.reminder_terms:
        found.append("Zahlungserinnerung Mahnung Vollstreckung: " + ", ".join(analysis.reminder_terms))
    return [q for q in found if q.strip()]


def find_passages(analysis: Analysis, kb: KnowledgeBase, k: int = PASSAGES) -> list[Hit]:
    """The best passages over all queries, each passage once and at most PER_PAGE from one page.

    Without the limit, a long page crowds out the others: for a made-up bank letter about higher
    fees, 4 of 5 passages came from one page on bank fees, and the page on what to do when the
    account gets more expensive was missed.
    """
    best: dict[str, Hit] = {}
    for query in queries(analysis):
        for hit in kb.search(query, k=3 * k, topic=analysis.fields.letter_type):
            if hit.passage.id not in best or hit.score > best[hit.passage.id].score:
                best[hit.passage.id] = hit
    chosen, per_page = [], {}
    for hit in sorted(best.values(), key=lambda hit: -hit.score):
        if per_page.get(hit.passage.page_id, 0) < PER_PAGE:
            chosen.append(hit)
            per_page[hit.passage.page_id] = per_page.get(hit.passage.page_id, 0) + 1
    return chosen[:k]


CURLY_QUOTES = re.compile(r"[„“”‚‘’«»]")


def plain_quotes(text: str) -> str:
    """German quotation marks („…“) made the model end its JSON text with ” instead of " and then repeat ”
    until Ollama stopped it (seen on a made-up letter). The model therefore only sees plain ones."""
    return CURLY_QUOTES.sub("'", text)


def _normal(text: str) -> str:
    return " ".join(re.sub(r"[„“”\"'‚‘’«»]", "", text).lower().split())


def quote_is_in(quote: str, passage: Passage) -> bool:
    quote = _normal(quote)
    return len(quote) >= MIN_QUOTE and fuzz.partial_ratio(quote, _normal(passage.text)) >= MIN_SCORE


def cut_at_curly_quote(text: str) -> str:
    """The model sometimes ends a text with ” and keeps writing: keep only what comes before it."""
    return re.split(r"[”“„]", text, maxsplit=1)[0].strip()


def numbers_match(translation: str, quote: str) -> bool:
    """Every number in the English translation must be in the German sentence (55.08 = 55,08)."""
    return set(re.findall(r"\d+", translation)) <= set(re.findall(r"\d+", quote))


def page_not_letter(point: str) -> str:
    """The model sometimes writes "The letter states ..." about a page: the page is not the letter."""
    return re.sub(r"^(According to the (information|letter|page),?|The letter (states|explains|says)( that)?)\s*",
                  "The page says that ", point, flags=re.I)


def explain_background(analysis: Analysis, kb: KnowledgeBase, model: str = LLM_MODEL) -> Background:
    hits = find_passages(analysis, kb)
    f = analysis.fields
    actions = "\n".join(f"- {action.value}" for action in f.actions) or "- nothing"
    letter = f"The letter, from {f.sender.value}:\n{f.summary}\n\nIt asks the reader to:\n{actions}"
    points, dropped = [], 0
    for hit in hits:
        if len(points) == MAX_POINTS:
            break
        passage = hit.passage
        message = plain_quotes(f"{letter}\n\nThe passage, from '{passage.title}' ({passage.heading or 'no heading'}):\n{passage.text}")
        try:
            check = ask(model, SYSTEM_PROMPT, message, PassageCheck)
        except ExtractionError:
            dropped += 1  # one unusable answer: skip this passage, keep the others
            continue
        if not check.helps:
            continue
        quote, point = cut_at_curly_quote(check.quote), page_not_letter(cut_at_curly_quote(check.point))
        if point and quote_is_in(quote, passage) and numbers_match(point, quote):
            points.append(SourcedPoint(point, quote, passage))
        else:
            dropped += 1
    return Background(points, dropped, hits)
