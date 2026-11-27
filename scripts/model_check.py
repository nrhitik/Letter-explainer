"""Phase 0 model check: compare local Ollama models on the made-up letters.

For every model and every sample letter in samples/, the script asks the model
for a fixed set of fields as JSON and reports:

  - speed: load time, seconds per letter, tokens per second
  - how much of the model fits in video memory (the rest runs from normal RAM)
  - whether the answer matches the schema
  - whether every quote really appears in the letter
  - a few key facts, compared with the answers we know are correct

The schema below is a first draft for this test only. The real field list is
decided together after looking at these results.

Usage (from the project folder):
    .venv\\Scripts\\python.exe scripts\\model_check.py
    .venv\\Scripts\\python.exe scripts\\model_check.py --models gemma3:4b
"""

from __future__ import annotations

import argparse
import json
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

DEFAULT_MODELS = ["gemma3:4b", "gemma3:12b", "qwen2.5:14b"]

# Same settings for every model so the comparison is fair.
OLLAMA_OPTIONS = {
    "temperature": 0,  # always take the most likely next token -> repeatable results
    "seed": 42,
    "num_ctx": 8192,  # context window; Ollama's default is smaller and silently cuts long input
}


# --- Draft schema: what we ask the model to return ----------------------------
# Every fact carries a "quote": the exact words from the letter it came from.
# Later this quote is what we look up on the page to draw the highlight.


class Fact(BaseModel):
    value: str = Field(description="The fact itself.")
    quote: str = Field(description="Exact text copied from the letter that shows this fact.")


class Reference(BaseModel):
    label: str = Field(description="The label as written in the letter, e.g. 'Kundennummer'.")
    value: str = Field(description="The number or code exactly as written.")
    quote: str = Field(description="Exact text copied from the letter.")


class Amount(BaseModel):
    amount: str = Field(description="The amount exactly as written, e.g. '55,08 Euro'.")
    meaning: str = Field(description="What this amount is, in plain English.")
    must_pay: bool = Field(description="True only if the letter asks the recipient to pay this amount.")
    quote: str = Field(description="Exact text copied from the letter.")


class Deadline(BaseModel):
    task: str = Field(description="What the recipient must do by this deadline, in plain English.")
    kind: Literal["fixed_date", "relative"]
    date: Optional[str] = Field(description="YYYY-MM-DD if the letter states a calendar date, otherwise null.")
    relative_text: Optional[str] = Field(
        description="The time-span wording if the deadline is relative, e.g. 'innerhalb von zwei Wochen', otherwise null."
    )
    quote: str = Field(description="Exact text copied from the letter.")


class LetterFields(BaseModel):
    """Facts extracted from one official German letter."""

    sender: Fact
    letter_date: Fact = Field(description="value in YYYY-MM-DD.")
    letter_type: Literal["health_insurance", "broadcasting_fee", "bank", "other"]
    references: list[Reference]
    amounts: list[Amount]
    deadlines: list[Deadline]
    required_action: Fact = Field(description="value: what the recipient has to do, in plain English.")
    summary: str = Field(description="2 to 4 sentences in plain English.")


SCHEMA = LetterFields.model_json_schema()

SYSTEM_PROMPT = f"""You read official German letters and extract facts for an English-speaking reader.

Rules:
- Use only information written in the letter. Never guess.
- Every "quote" must be copied exactly, character for character, from the letter: one sentence or less that shows the fact. Never translate or reword a quote.
- Write dates as YYYY-MM-DD.
- Do not calculate dates. If a deadline is a time span (for example "innerhalb von zwei Wochen"), set kind to "relative", copy the wording into relative_text and set date to null.
- Only list deadlines for things the recipient has to do.
- must_pay is true only if the letter asks the recipient to pay that amount.
- Write amounts exactly as they appear in the letter.
- If something is not in the letter, use an empty list.
- Write meaning, task, required_action and summary in simple English.

Answer with JSON that matches this schema:
{json.dumps(SCHEMA, indent=2)}"""


# --- Known correct answers for the made-up letters ------------------------------
# Each letter also has traps: amounts mentioned but not owed ("not_to_pay") and
# dates that appear in the letter but are not deadlines ("not_a_deadline").

EXPECTED = {
    "health_insurance_01": {
        "letter_type": "health_insurance",
        "letter_date": "2026-11-12",
        "sender_contains": "Nordstern",
        "references": ["BV-2026-448812", "A123456789"],
        "must_pay": [],
        "not_to_pay": ["245,67"],  # only what she would pay IF the insurance ended
        "deadline_kind": "relative",
        "deadline_date": None,
        "not_a_deadline": [],
    },
    "bank_01": {
        "letter_type": "bank",
        "letter_date": "2026-11-03",
        "sender_contains": "Beispielbank",
        "references": ["7781 2345"],
        "must_pay": [],
        "not_to_pay": [],  # future fees: whether these count as "to pay" is still undecided
        "deadline_kind": "fixed_date",
        "deadline_date": "2027-01-15",
        "not_a_deadline": ["2027-02-01"],  # the date the new fees start
    },
    "rundfunk_01": {
        "letter_type": "broadcasting_fee",
        "letter_date": "2026-11-20",
        "sender_contains": "Beitragsservice",
        "references": ["123 456 789"],
        "must_pay": ["55,08"],
        "not_to_pay": ["8,00"],  # surcharge only if not paid
        "deadline_kind": "relative",
        "deadline_date": None,
        "not_a_deadline": ["2026-11-15"],  # the original due date, already past
    },
}


# --- Checks ----------------------------------------------------------------------


def normalize(text: str) -> str:
    """Collapse every run of whitespace (spaces, line breaks) into a single space."""
    return " ".join(text.split())


def check_quotes(fields: LetterFields, letter_text: str) -> tuple[int, int]:
    """Count how many quotes appear word for word in the letter."""
    quotes = [fields.sender.quote, fields.letter_date.quote, fields.required_action.quote]
    quotes += [r.quote for r in fields.references]
    quotes += [a.quote for a in fields.amounts]
    quotes += [d.quote for d in fields.deadlines]
    letter = normalize(letter_text)
    found = sum(1 for q in quotes if q.strip() and normalize(q) in letter)
    return found, len(quotes)


def check_facts(fields: LetterFields, expected: dict) -> list[tuple[str, bool]]:
    """Return (description, passed) for every key fact we know the answer to."""
    results: list[tuple[str, bool]] = []

    results.append((f"letter type is {expected['letter_type']}", fields.letter_type == expected["letter_type"]))
    results.append((f"letter date is {expected['letter_date']}", fields.letter_date.value.strip() == expected["letter_date"]))
    results.append(
        (f"sender mentions {expected['sender_contains']}", expected["sender_contains"].lower() in fields.sender.value.lower())
    )

    ref_values = [r.value.replace(" ", "") for r in fields.references]
    for ref in expected["references"]:
        wanted = ref.replace(" ", "")
        results.append((f"reference {ref} found", any(wanted in v for v in ref_values)))

    owed = [a.amount for a in fields.amounts if a.must_pay]
    for amount in expected["must_pay"]:
        results.append((f"{amount} marked as to pay", any(amount in a for a in owed)))
    for amount in expected["not_to_pay"]:
        results.append((f"{amount} NOT marked as to pay", not any(amount in a for a in owed)))

    kinds = [d.kind for d in fields.deadlines]
    dates = [d.date for d in fields.deadlines]
    results.append((f"has a {expected['deadline_kind']} deadline", expected["deadline_kind"] in kinds))
    if expected["deadline_date"]:
        results.append((f"deadline date is {expected['deadline_date']}", expected["deadline_date"] in dates))
    for wrong in expected["not_a_deadline"]:
        results.append((f"{wrong} NOT listed as a deadline", wrong not in dates))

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
            facts = check_facts(fields, EXPECTED[path.stem])
            passed = sum(ok for _, ok in facts)
            row.update(
                schema_ok=True,
                quotes_found=found,
                quotes_total=total,
                facts_passed=passed,
                facts_total=len(facts),
                facts_failed=[name for name, ok in facts if not ok],
                parsed=fields.model_dump(),
            )
            rows.append(row)

            print(
                f"  {path.stem:22} {wall:6.1f}s  {row['tokens_per_s'] or 0:5.1f} tok/s  "
                f"quotes {found}/{total}  facts {passed}/{len(facts)}",
                flush=True,
            )
            for name in row["facts_failed"]:
                print(f"      x {name}", flush=True)

        unload_all()

    # Summary per model
    print("\n=== Summary ===")
    print(f"{'model':14} {'on GPU':>7} {'load':>6} {'s/letter':>9} {'tok/s':>6} {'schema':>7} {'quotes':>8} {'facts':>7}")
    for model in args.models:
        mine = [r for r in rows if r["model"] == model and "error" not in r]
        if not mine:
            continue
        ok = [r for r in mine if r.get("schema_ok")]
        share = mine[0].get("gpu_share")
        load = mine[0]["load_s"]
        per_letter = sum(r["wall_s"] - r["load_s"] for r in mine) / len(mine)
        tps = [r["tokens_per_s"] for r in mine if r["tokens_per_s"]]
        quotes = f"{sum(r['quotes_found'] for r in ok)}/{sum(r['quotes_total'] for r in ok)}"
        facts = f"{sum(r['facts_passed'] for r in ok)}/{sum(r['facts_total'] for r in ok)}"
        print(
            f"{model:14} {f'{share:.0%}' if share is not None else '?':>7} {load:5.1f}s {per_letter:8.1f}s "
            f"{sum(tps) / len(tps) if tps else 0:6.1f} {f'{len(ok)}/{len(mine)}':>7} {quotes:>8} {facts:>7}"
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
