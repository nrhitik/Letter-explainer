"""Phase 0 model check: compare local Ollama models on the made-up letters.

For every model and every sample letter in samples/, the script asks the model
for the agreed set of fields as JSON and reports:

  - speed: load time, seconds per letter, tokens per second
  - how much of the model fits in video memory (the rest runs from normal RAM)
  - whether the answer matches the schema
  - whether every quote really appears in the letter
  - whether the explanations are in English rather than German
  - key facts, compared with the answers we know are correct

Usage (from the project folder):
    .venv\\Scripts\\python.exe scripts\\model_check.py
    .venv\\Scripts\\python.exe scripts\\model_check.py --models gemma3:4b
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

import ollama
from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parents[1]
SAMPLES_DIR = ROOT / "samples"
OUTPUT_DIR = ROOT / "outputs" / "model_check"

DEFAULT_MODELS = ["gemma3:4b", "gemma3:12b"]

# Same settings for every model so the comparison is fair.
OLLAMA_OPTIONS = {
    "temperature": 0,  # always take the most likely next token -> repeatable results
    "seed": 42,
    "num_ctx": 8192,  # context window; Ollama's default is smaller and silently cuts long input
}


# --- Schema: what we ask the model to return -----------------------------------
# Every fact carries a "quote": the exact words from the letter it came from.
# Later this quote is what we look up on the page to draw the highlight.
# The quote comes first in each object, so the model finds the passage in the
# letter before it states the fact.


class Fact(BaseModel):
    quote: str = Field(description="Exact text copied from the letter that shows this fact.")
    value: str = Field(description="The fact itself.")


class Reference(BaseModel):
    quote: str = Field(description="Exact text copied from the letter.")
    label: str = Field(description="The label as written in the letter, e.g. 'Kundennummer'.")
    value: str = Field(description="The number or code exactly as written.")


class Amount(BaseModel):
    quote: str = Field(description="Exact text copied from the letter.")
    amount: str = Field(description="The amount exactly as written, e.g. '55,08 Euro'.")
    category: Literal["pay", "receive", "only_if", "info"]
    meaning: str = Field(description="What this amount is, in plain English.")


class Deadline(BaseModel):
    quote: str = Field(description="Exact text copied from the letter.")
    task: str = Field(description="What the recipient must do by this deadline, in plain English.")
    kind: Literal["fixed_date", "relative"]
    date: Optional[str] = Field(description="YYYY-MM-DD for a fixed_date deadline, otherwise null.")
    count: Optional[int] = Field(description="For a relative deadline: the number, e.g. 2 for 'zwei Wochen'. Otherwise null.")
    unit: Optional[Literal["days", "weeks", "months"]] = Field(description="For a relative deadline, otherwise null.")
    starts_from: Optional[Literal["receipt", "letter_date", "unclear"]] = Field(
        description="For a relative deadline: when the time span starts. Otherwise null."
    )


class LetterFields(BaseModel):
    """Facts extracted from one official German letter."""

    sender: Fact
    sender_kind: Literal["public_body", "company"]
    letter_type: Literal["health_insurance", "broadcasting_fee", "bank", "other"]
    letter_date: Fact = Field(description="value in YYYY-MM-DD.")
    references: list[Reference]
    amounts: list[Amount]
    deadlines: list[Deadline]
    action_needed: bool
    actions: list[Fact] = Field(description="Each value is one thing the recipient has to do, in plain English.")
    is_reminder_or_enforcement: bool
    summary: str = Field(description="2 to 4 sentences in plain English.")


SCHEMA = LetterFields.model_json_schema()

SYSTEM_PROMPT = f"""You read official German letters and extract facts for an English-speaking reader.

General rules:
- Use only information written in the letter. Never guess.
- Every "quote" must be copied exactly, character for character, from the letter: one sentence or less that shows the fact. Never translate or reword a quote.
- Write every explanation (meaning, task, actions, summary) in simple English. German words may appear only inside quotes, or in brackets after the English word, e.g. "late payment surcharge (Säumniszuschlag)".
- Write dates as YYYY-MM-DD.
- If something is not in the letter, use an empty list.

letter_type:
- health_insurance: from a health insurer (Krankenkasse or Krankenversicherung).
- broadcasting_fee: about the Rundfunkbeitrag, usually from the Beitragsservice.
- bank: from a bank or savings bank (Bank, Sparkasse).
- other: anything else.

sender_kind:
- public_body: a public authority or office, a statutory health insurer (every "Krankenkasse"), or the Beitragsservice.
- company: a private company, for example a bank or a private health insurer ("private Krankenversicherung").

amounts: list every amount of money in the letter, written exactly as it appears, each with a category:
- pay: the letter asks the recipient to pay it.
- receive: the recipient will get this money, e.g. a refund.
- only_if: it applies only if something happens, e.g. a surcharge if a payment is late.
- info: any other amount, e.g. old or new prices.

deadlines: list only deadlines for things the recipient has to do. A date that has already passed, or the date a change takes effect, is not a deadline.
- A calendar date: kind "fixed_date" and the date.
- A time span such as "innerhalb von zwei Wochen": kind "relative", date null, count and unit (e.g. 2 and "weeks"), and starts_from:
  - "receipt" if the span starts when the letter is received ("nach Zugang", "nach Erhalt", "nach Bekanntgabe"),
  - "letter_date" if it starts from the date of the letter,
  - "unclear" if the letter does not say.
- Never calculate a date yourself.

action_needed: true if the recipient has to do something. List each action in actions.
is_reminder_or_enforcement: true if the letter is a payment reminder (Zahlungserinnerung, Mahnung) or announces enforcement (Vollstreckung, Pfändung).

Answer with JSON that matches this schema:
{json.dumps(SCHEMA, indent=2)}"""


# --- Known correct answers for the made-up letters ------------------------------
# "amounts" maps each amount to the categories we accept for it.
# "not_a_deadline" lists dates that appear in the letter but are not deadlines.

EXPECTED = {
    "health_insurance_01": {
        "letter_type": "health_insurance",
        "sender_kind": "public_body",
        "letter_date": "2026-11-12",
        "sender_contains": "Nordstern",
        "references": ["BV-2026-448812", "A123456789"],
        "amounts": {"245,67": ["only_if"]},  # only if the family insurance ends
        "deadline": {"kind": "relative", "count": 4, "unit": "weeks", "starts_from": "receipt"},
        "not_a_deadline": [],
        "action_needed": True,
        "is_reminder": False,
    },
    "bank_01": {
        "letter_type": "bank",
        "sender_kind": "company",
        "letter_date": "2026-11-03",
        "sender_contains": "Beispielbank",
        "references": ["7781 2345"],
        "amounts": {"4,90": ["info"], "6,90": ["info", "only_if"], "12,00": ["info", "only_if"]},
        "deadline": {"kind": "fixed_date", "date": "2027-01-15"},
        "not_a_deadline": ["2027-02-01"],  # the date the new fees start
        "action_needed": True,
        "is_reminder": False,
    },
    "rundfunk_01": {
        "letter_type": "broadcasting_fee",
        "sender_kind": "public_body",
        "letter_date": "2026-11-20",
        "sender_contains": "Beitragsservice",
        "references": ["123 456 789"],
        "amounts": {"55,08": ["pay"], "8,00": ["only_if"]},  # surcharge only if not paid
        "deadline": {"kind": "relative", "count": 2, "unit": "weeks", "starts_from": "unclear"},
        "not_a_deadline": ["2026-11-15"],  # the original due date, already past
        "action_needed": True,
        "is_reminder": True,
    },
}


# --- Checks ----------------------------------------------------------------------


def normalize(text: str) -> str:
    """Collapse every run of whitespace (spaces, line breaks) into a single space."""
    return " ".join(text.split())


def check_quotes(fields: LetterFields, letter_text: str) -> tuple[int, int]:
    """Count how many quotes appear word for word in the letter."""
    quotes = [fields.sender.quote, fields.letter_date.quote]
    quotes += [x.quote for x in fields.references + fields.actions]
    quotes += [a.quote for a in fields.amounts]
    quotes += [d.quote for d in fields.deadlines]
    letter = normalize(letter_text)
    found = sum(1 for q in quotes if q.strip() and normalize(q) in letter)
    return found, len(quotes)


# Common short words. A text with more German ones than English ones is German.
# Words that exist in both languages ("in", "an", "so") are left out.
GERMAN_WORDS = {
    "der", "die", "das", "und", "ist", "nicht", "sie", "ihr", "ihre", "ihren", "ihrem", "den", "dem",
    "des", "für", "mit", "von", "zu", "auf", "wir", "bitte", "werden", "wird", "ein", "eine", "einen",
    "im", "zum", "zur", "bei", "oder", "auch", "bis", "dieses", "diesen", "noch",
}
ENGLISH_WORDS = {
    "the", "and", "is", "not", "you", "your", "to", "of", "for", "with", "by", "be", "will", "must",
    "a", "this", "that", "if", "on", "are", "has", "have", "or", "until",
}


def looks_german(text: str) -> bool:
    words = re.findall(r"[a-zäöüß]+", text.lower())
    return sum(w in GERMAN_WORDS for w in words) > sum(w in ENGLISH_WORDS for w in words)


def check_english(fields: LetterFields) -> tuple[list[str], int]:
    """Return the explanation texts that look German, and how many texts were checked."""
    texts = [a.meaning for a in fields.amounts]
    texts += [d.task for d in fields.deadlines]
    texts += [a.value for a in fields.actions]
    texts.append(fields.summary)
    return [t for t in texts if looks_german(t)], len(texts)


def check_facts(fields: LetterFields, exp: dict) -> list[tuple[str, bool]]:
    """Return (description, passed) for every key fact we know the answer to."""
    results: list[tuple[str, bool]] = []

    def add(name: str, ok: object) -> None:
        results.append((name, bool(ok)))

    add(f"letter type is {exp['letter_type']}", fields.letter_type == exp["letter_type"])
    add(f"sender kind is {exp['sender_kind']}", fields.sender_kind == exp["sender_kind"])
    add(f"letter date is {exp['letter_date']}", fields.letter_date.value.strip() == exp["letter_date"])
    add(f"sender mentions {exp['sender_contains']}", exp["sender_contains"].lower() in fields.sender.value.lower())

    ref_values = [r.value.replace(" ", "") for r in fields.references]
    for ref in exp["references"]:
        add(f"reference {ref} found", any(ref.replace(" ", "") in v for v in ref_values))

    for number, allowed in exp["amounts"].items():
        matches = [a for a in fields.amounts if number in a.amount]
        if not matches:
            add(f"amount {number} listed", False)
        else:
            got = "/".join(sorted({a.category for a in matches}))
            add(f"amount {number} is {' or '.join(allowed)} (got {got})", all(a.category in allowed for a in matches))

    d = exp["deadline"]
    if d["kind"] == "fixed_date":
        add(f"deadline on {d['date']}", any(x.kind == "fixed_date" and x.date == d["date"] for x in fields.deadlines))
    else:
        rel = [x for x in fields.deadlines if x.kind == "relative"]
        add("has a relative deadline", rel)
        add(f"deadline is {d['count']} {d['unit']}", any(x.count == d["count"] and x.unit == d["unit"] for x in rel))
        got = "/".join(sorted({str(x.starts_from) for x in rel})) or "none"
        add(f"deadline starts from {d['starts_from']} (got {got})", any(x.starts_from == d["starts_from"] for x in rel))
    for wrong in exp["not_a_deadline"]:
        add(f"{wrong} NOT listed as a deadline", wrong not in [x.date for x in fields.deadlines])

    add(f"action needed is {exp['action_needed']}", fields.action_needed == exp["action_needed"])
    add(f"reminder/enforcement is {exp['is_reminder']}", fields.is_reminder_or_enforcement == exp["is_reminder"])

    return results


# --- Talking to Ollama ---------------------------------------------------------


def unload_all() -> None:
    """Remove every loaded model from memory so each model starts from the same state."""
    for m in ollama.ps().models:
        ollama.generate(model=m.model, prompt="", keep_alive=0)
    time.sleep(2)  # give the driver a moment to free video memory


def gpu_share(model: str) -> Optional[float]:
    """Fraction of the loaded model that sits in video memory (1.0 = all on the GPU)."""
    for m in ollama.ps().models:
        if m.model == model and m.size:
            return m.size_vram / m.size
    return None


def seconds(ns: Optional[int]) -> float:
    return (ns or 0) / 1e9


def run_one(model: str, letter_text: str) -> tuple[ollama.ChatResponse, float]:
    started = time.perf_counter()
    response = ollama.chat(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Letter:\n\n{letter_text}"},
        ],
        format=SCHEMA,  # Ollama forces the output to follow this JSON schema
        options=OLLAMA_OPTIONS,
    )
    return response, time.perf_counter() - started


# --- Main -----------------------------------------------------------------------


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # umlauts and € in the Windows console

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    args = parser.parse_args()

    try:
        installed = {m.model for m in ollama.list().models}
    except Exception as exc:  # usually: the Ollama app is not running
        print(f"Cannot reach Ollama: {exc}")
        return 1

    samples = sorted(SAMPLES_DIR.glob("*.txt"))
    rows: list[dict] = []

    for model in args.models:
        if model not in installed:
            print(f"\n=== {model}: not installed, skipped ===")
            continue

        print(f"\n=== {model} ===", flush=True)
        unload_all()

        for i, path in enumerate(samples):
            letter_text = path.read_text(encoding="utf-8")
            row: dict = {"model": model, "letter": path.stem}
            try:
                response, wall = run_one(model, letter_text)
            except Exception as exc:
                print(f"  {path.stem:22} ERROR: {exc}", flush=True)
                row["error"] = str(exc)
                rows.append(row)
                continue

            if i == 0:
                row["gpu_share"] = gpu_share(model)

            gen_s = seconds(response.eval_duration)
            row.update(
                wall_s=round(wall, 1),
                load_s=round(seconds(response.load_duration), 1),
                prompt_tokens=response.prompt_eval_count,
                output_tokens=response.eval_count,
                tokens_per_s=round((response.eval_count or 0) / gen_s, 1) if gen_s else None,
                raw=response.message.content,
            )

            try:
                fields = LetterFields.model_validate_json(response.message.content)
            except ValidationError as exc:
                row["schema_ok"] = False
                row["schema_error"] = str(exc)
                print(f"  {path.stem:22} {wall:6.1f}s  schema FAILED", flush=True)
                rows.append(row)
                continue

            found, total = check_quotes(fields, letter_text)
            german, checked = check_english(fields)
            facts = check_facts(fields, EXPECTED[path.stem])
            passed = sum(ok for _, ok in facts)
            row.update(
                schema_ok=True,
                quotes_found=found,
                quotes_total=total,
                english_ok=checked - len(german),
                english_total=checked,
                german_texts=german,
                facts_passed=passed,
                facts_total=len(facts),
                facts_failed=[name for name, ok in facts if not ok],
                parsed=fields.model_dump(),
            )
            rows.append(row)

            print(
                f"  {path.stem:22} {wall:6.1f}s  {row['tokens_per_s'] or 0:5.1f} tok/s  "
                f"quotes {found}/{total}  english {checked - len(german)}/{checked}  facts {passed}/{len(facts)}",
                flush=True,
            )
            for name in row["facts_failed"]:
                print(f"      x {name}", flush=True)
            for text in german:
                print(f"      x German text: {text!r}", flush=True)

        unload_all()

    # Summary per model
    print("\n=== Summary ===")
    print(
        f"{'model':14} {'on GPU':>7} {'load':>6} {'s/letter':>9} {'tok/s':>6} "
        f"{'schema':>7} {'quotes':>8} {'english':>8} {'facts':>7}"
    )
    for model in args.models:
        mine = [r for r in rows if r["model"] == model and "error" not in r]
        if not mine:
            continue
        ok = [r for r in mine if r.get("schema_ok")]
        share = mine[0].get("gpu_share")
        load = mine[0]["load_s"]
        per_letter = sum(r["wall_s"] - r["load_s"] for r in mine) / len(mine)
        tps = [r["tokens_per_s"] for r in mine if r["tokens_per_s"]]

        def ratio(good_key: str, total_key: str) -> str:
            return f"{sum(r[good_key] for r in ok)}/{sum(r[total_key] for r in ok)}"

        quotes = ratio("quotes_found", "quotes_total")
        english = ratio("english_ok", "english_total")
        facts = ratio("facts_passed", "facts_total")
        print(
            f"{model:14} {f'{share:.0%}' if share is not None else '?':>7} {load:5.1f}s {per_letter:8.1f}s "
            f"{sum(tps) / len(tps) if tps else 0:6.1f} {f'{len(ok)}/{len(mine)}':>7} "
            f"{quotes:>8} {english:>8} {facts:>7}"
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUTPUT_DIR / f"model_check_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(
        json.dumps({"run_at": datetime.now().isoformat(), "options": OLLAMA_OPTIONS, "rows": rows}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nFull answers saved to {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
