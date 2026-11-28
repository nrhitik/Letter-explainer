"""Compare the tool's answer for a letter with the hand-written correct answer.

Single fields (letter type, sender kind, sender, letter date, action needed)
are right or wrong. Lists are matched item by item:

  references  matched ignoring spaces and punctuation; IBANs are left out on both
              sides, because the IBAN checksum checks those separately
  amounts     matched by value (55,08 = 55.08); then the category is checked.
              Each distinct amount and category counts once, even if the letter
              repeats it. "Key amounts" are the ones to pay or receive: found
              only with the right category, and every key amount the tool gives
              that is not one of them counts against it (a false "you pay")
  deadlines   matched by date (fixed) or by count + unit (relative); then the
              starting point is checked as "receipt" vs "not receipt", the only
              difference the deadline calculator makes

For lists we count how many correct items the tool found (recall) and how many
of the tool's items are correct (precision).

An answer file with "scope: key_fields" lists no reference numbers and only the
amounts to pay or receive. For it, references and "all amounts" are not scored
(nothing expected, nothing counted from the tool); key amounts and everything
else are scored as usual.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation

from rapidfuzz import fuzz

from .checks import parse_iso_date
from .pipeline import Analysis

SINGLE_FIELDS = ("letter_type", "sender_kind", "sender", "letter_date", "action_needed")
LIST_FIELDS = ("references", "amounts", "key_amounts", "deadlines")
KEY_CATEGORIES = ("pay", "receive")


@dataclass
class ListScore:
    found: int = 0  # correct items the tool also gave
    expected: int = 0  # correct items (from the answer file)
    predicted: int = 0  # items the tool gave
    detail_right: int = 0  # among found: category (amounts) / starting point (deadlines) right
    detail_total: int = 0


@dataclass
class LetterScore:
    letter: str
    single: dict[str, bool]
    references: ListScore
    amounts: ListScore
    key_amounts: ListScore  # amounts to pay or receive
    deadlines: ListScore
    quotes: dict[str, int] = field(default_factory=dict)  # evidence status -> count
    seconds: float = 0.0
    failed: bool = False  # the tool gave no answer at all; counts as all wrong

    def as_dict(self) -> dict:
        return asdict(self)


# --- normalising -----------------------------------------------------------------


def parse_amount(text: object) -> Decimal | None:
    """'1.234,56 Euro' -> 1234.56, '55,08' -> 55.08, '55.08' -> 55.08. None if there is no number."""
    match = re.search(r"\d[\d.,]*", str(text))
    if not match:
        return None
    number = match.group(0).rstrip(".,")
    if "," in number:  # German: dots group thousands, comma before the cents
        number = number.replace(".", "").replace(",", ".")
    elif number.count(".") == 1 and len(number.split(".")[1]) == 2:
        pass  # English decimal point, e.g. 55.08
    else:
        number = number.replace(".", "")  # 1.234 = one thousand two hundred thirty-four
    try:
        return Decimal(number).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def normalize_reference(value: object) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(value)).upper()


def is_iban(label: object, value: object) -> bool:
    return "iban" in str(label).lower() or bool(re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", normalize_reference(value)))


def same_sender(expected: str, predicted: str) -> bool:
    """Names may be written a little differently ('TK' vs 'Techniker Krankenkasse (TK)')."""
    a, b = " ".join(expected.lower().split()), " ".join(predicted.lower().split())
    return bool(a and b) and (a in b or b in a or fuzz.token_set_ratio(a, b) >= 85)


def _as_date(value: object) -> dt.date | None:
    if isinstance(value, dt.date):
        return value
    return parse_iso_date(str(value)) if value is not None else None


# --- comparing one letter ----------------------------------------------------------


def _score_references(expected: list[dict], analysis: Analysis) -> ListScore:
    wanted = {normalize_reference(r["value"]) for r in expected if not is_iban(r.get("label"), r["value"])}
    given = {normalize_reference(r.value) for r in analysis.fields.references if not is_iban(r.label, r.value)}
    wanted.discard("")
    given.discard("")

    def matches(w: str) -> bool:  # equal, or one contains the other (e.g. with a label in front)
        return any(w == g or (min(len(w), len(g)) >= 6 and (w in g or g in w)) for g in given)

    return ListScore(found=sum(matches(w) for w in wanted), expected=len(wanted), predicted=len(given))


def _distinct_expected_amounts(expected: list[dict]) -> list[tuple]:
    return list(dict.fromkeys((parse_amount(a["amount"]), a["category"]) for a in expected))


def _score_amounts(expected: list[dict], analysis: Analysis) -> tuple[ListScore, ListScore]:
    """(all amounts, key amounts to pay or receive)."""
    wanted = _distinct_expected_amounts(expected)
    given = list(dict.fromkeys((parse_amount(a.amount), a.category) for a in analysis.fields.amounts))
    score = ListScore(expected=len(wanted), predicted=len(given))
    unused = list(given)
    for value, category in wanted:
        match = next((g for g in unused if g[0] is not None and g[0] == value), None)
        if match:
            unused.remove(match)
            score.found += 1
            score.detail_total += 1
            score.detail_right += match[1] == category

    key_wanted = [w for w in wanted if w[1] in KEY_CATEGORIES]
    key_given = [g for g in given if g[1] in KEY_CATEGORIES]
    key = ListScore(found=sum(w in key_given for w in key_wanted), expected=len(key_wanted), predicted=len(key_given))
    return score, key


def _score_deadlines(expected: list[dict], analysis: Analysis) -> ListScore:
    given = list(analysis.fields.deadlines)
    score = ListScore(expected=len(expected), predicted=len(given))
    for want in expected:
        if want["kind"] == "fixed_date":
            target = _as_date(want.get("date"))
            match = next((g for g in given if g.kind == "fixed_date" and parse_iso_date(g.date) == target), None)
        else:
            match = next(
                (g for g in given if g.kind == "relative" and g.count == want.get("count") and g.unit == want.get("unit")),
                None,
            )
        if match:
            given.remove(match)
            score.found += 1
            if want["kind"] == "relative":
                score.detail_total += 1
                score.detail_right += (want.get("starts_from") == "receipt") == (match.starts_from == "receipt")
    return score


def key_fields_only(expected: dict) -> bool:
    return expected.get("scope") == "key_fields"


def expected_senders(expected: dict) -> list[str]:
    """The answer file may give one sender name or a list of acceptable ones."""
    sender = expected["sender"]
    return [str(name) for name in sender] if isinstance(sender, list) else [str(sender)]


def compare(letter: str, expected: dict, analysis: Analysis) -> LetterScore:
    f = analysis.fields
    single = {
        "letter_type": expected["letter_type"] == f.letter_type,
        "sender_kind": expected["sender_kind"] == f.sender_kind,
        "sender": any(same_sender(name, f.sender.value) for name in expected_senders(expected)),
        "letter_date": _as_date(expected["letter_date"]) == analysis.letter_date,
        "action_needed": expected["action_needed"] == f.action_needed,
    }
    quotes: dict[str, int] = {}
    for ev in analysis.evidence:
        quotes[ev.status] = quotes.get(ev.status, 0) + 1
    amounts, key_amounts = _score_amounts(expected.get("amounts") or [], analysis)
    key_only = key_fields_only(expected)
    return LetterScore(
        letter=letter,
        single=single,
        references=ListScore() if key_only else _score_references(expected.get("references") or [], analysis),
        amounts=ListScore() if key_only else amounts,
        key_amounts=key_amounts,
        deadlines=_score_deadlines(expected.get("deadlines") or [], analysis),
        quotes=quotes,
        seconds=round(sum(analysis.seconds.values()), 1),
    )


def failed(letter: str, expected: dict) -> LetterScore:
    """Score for a letter the tool could not answer: everything counts as wrong, nothing as skipped."""
    amounts = _distinct_expected_amounts(expected.get("amounts") or [])
    key_only = key_fields_only(expected)
    references = [r for r in expected.get("references") or [] if not is_iban(r.get("label"), r["value"])]
    return LetterScore(
        letter=letter,
        single={name: False for name in SINGLE_FIELDS},
        references=ListScore(expected=0 if key_only else len(references)),
        amounts=ListScore(expected=0 if key_only else len(amounts)),
        key_amounts=ListScore(expected=len([a for a in amounts if a[1] in KEY_CATEGORIES])),
        deadlines=ListScore(expected=len(expected.get("deadlines") or [])),
        failed=True,
    )


# --- many letters ------------------------------------------------------------------


def ratio(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "n/a"


def letter_line(score: LetterScore) -> str:
    """One line per letter: numbers and field names only, never letter content."""
    if score.failed:
        return f"{score.letter}: no answer from the tool (counted as all wrong)"
    wrong = [name for name, ok in score.single.items() if not ok]
    found = sum(score.quotes.get(s, 0) for s in ("exact", "close"))
    return (
        f"{score.letter}: wrong: {', '.join(wrong) or 'none'} | "
        f"references {score.references.found}/{score.references.expected} (tool gave {score.references.predicted}) | "
        f"amounts {score.amounts.found}/{score.amounts.expected} (tool gave {score.amounts.predicted}, "
        f"category right {score.amounts.detail_right}/{score.amounts.detail_total}) | "
        f"pay/receive {score.key_amounts.found}/{score.key_amounts.expected} (tool gave {score.key_amounts.predicted}) | "
        f"deadlines {score.deadlines.found}/{score.deadlines.expected} (tool gave {score.deadlines.predicted}) | "
        f"quotes found {found}/{sum(score.quotes.values())} | {score.seconds:.0f} s"
    )


def summarize(scores: list[LetterScore]) -> dict:
    """Totals over all letters, as numbers (for the README and for comparing runs)."""
    summary: dict = {"letters": len(scores), "failed": sum(s.failed for s in scores)}
    for name in SINGLE_FIELDS:
        summary[name] = {"right": sum(s.single[name] for s in scores), "total": len(scores)}
    for name in LIST_FIELDS:
        parts = [getattr(s, name) for s in scores]
        summary[name] = {key: sum(getattr(p, key) for p in parts) for key in ("found", "expected", "predicted", "detail_right", "detail_total")}
    summary["quotes"] = {status: sum(s.quotes.get(status, 0) for s in scores) for status in ("exact", "close", "not found")}
    summary["seconds_per_letter"] = round(sum(s.seconds for s in scores) / len(scores), 1) if scores else None
    return summary


SINGLE_LABELS = {"letter_type": "Letter type", "sender_kind": "Sender kind", "sender": "Sender",
                 "letter_date": "Letter date", "action_needed": "Action needed"}
LIST_LABELS = {"references": ("References", None), "amounts": ("Amounts", "category right"),
               "key_amounts": ("Pay/receive", None), "deadlines": ("Deadlines", "start right")}


def summary_table(summary: dict) -> str:
    lines = [f"Letters scored: {summary['letters']} (no answer from the tool: {summary['failed']})", ""]
    for name, label in SINGLE_LABELS.items():
        lines.append(f"{label:16} {ratio(summary[name]['right'], summary[name]['total'])}")
    for name, (label, detail) in LIST_LABELS.items():
        s = summary[name]
        line = f"{label:16} found {ratio(s['found'], s['expected'])}, correct of the tool's {ratio(s['found'], s['predicted'])}"
        if detail:
            line += f", {detail} {ratio(s['detail_right'], s['detail_total'])}"
        lines.append(line)
    q = summary["quotes"]
    total = sum(q.values())
    lines.append(f"{'Quotes':16} in the letter {ratio(q['exact'] + q['close'], total)} (exact {q['exact']}, close {q['close']}, not found {q['not found']})")
    lines.append(f"{'Time':16} {summary['seconds_per_letter']} s per letter")
    return "\n".join(lines)


# --- several runs over the same letters ------------------------------------------------
#
# The model does not always give the same answer, even with temperature 0 and a
# fixed seed, so one run can be a little lucky or unlucky. Running the same
# letters several times shows how much the scores move.


def scores(summary: dict) -> dict[str, tuple[int, int]]:
    """Every score in a summary as (part, whole), e.g. 'References found': (10, 12)."""
    result = {label: (summary[name]["right"], summary[name]["total"]) for name, label in SINGLE_LABELS.items()}
    for name, (label, detail) in LIST_LABELS.items():
        s = summary[name]
        result[f"{label} found"] = (s["found"], s["expected"])
        result[f"{label} correct of the tool's"] = (s["found"], s["predicted"])
        if detail:
            result[f"{label} {detail}"] = (s["detail_right"], s["detail_total"])
    q = summary["quotes"]
    result["Quotes in the letter"] = (q["exact"] + q["close"], sum(q.values()))
    return result


def spread_table(summaries: list[dict]) -> str:
    """Each score over several runs: average (lowest-highest)."""
    lines = [f"{len(summaries)} runs over the same {summaries[0]['letters']} letters: average (lowest-highest)", ""]
    per_run = [scores(s) for s in summaries]
    for name in per_run[0]:
        shares = [part / whole for part, whole in (run[name] for run in per_run) if whole]
        if shares:
            lines.append(f"{name:36} {sum(shares) / len(shares):4.0%} ({min(shares):.0%}-{max(shares):.0%})")
        else:
            lines.append(f"{name:36} n/a")
    seconds = [s["seconds_per_letter"] for s in summaries if s["seconds_per_letter"] is not None]
    if seconds:
        lines.append(f"{'Time per letter':36} {sum(seconds) / len(seconds):.1f} s ({min(seconds):.1f}-{max(seconds):.1f})")
    return "\n".join(lines)
