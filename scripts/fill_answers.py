"""Fill in a FINAL letter's answers by answering simple questions, one at a time.

You read the letter; the helper asks; it writes answers.yaml in the right format
(key fields only, "scope: key_fields"). Everything stays on this computer, and
the tool itself is never run on the letter.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.fill_answers          (the next final letter not filled in yet)
    .venv\\Scripts\\python.exe -m scripts.fill_answers L002     (this final letter)

Press Ctrl+C at any time to stop without saving.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path
from typing import Callable, TypeVar

import yaml

from letter_explainer.answers import check, is_empty, load

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Letter"
SPLIT = ROOT / "data" / "split.yaml"

T = TypeVar("T")

LETTER_TYPES = {"1": ("health_insurance", "health insurance (Krankenkasse, Krankenversicherung)"),
                "2": ("broadcasting_fee", "broadcasting fee (Rundfunkbeitrag, Beitragsservice)"),
                "3": ("bank", "bank (Bank, Sparkasse)"),
                "4": ("other", "other")}
SENDER_KINDS = {"1": ("public_body", "public body: an authority, any statutory Krankenkasse, the Beitragsservice"),
                "2": ("company", "company: a bank, a private company, a private health insurer")}
MONEY = {"1": ("pay", "you have to pay it"), "2": ("receive", "you will get it")}
DEADLINE_KINDS = {"1": ("fixed_date", "a date, e.g. 'bis zum 15.01.2027'"),
                  "2": ("relative", "a time span, e.g. 'innerhalb von zwei Wochen'")}
UNITS = {"1": ("days", "days (Tage)"), "2": ("weeks", "weeks (Wochen)"), "3": ("months", "months (Monate)")}
STARTS = {"1": ("receipt", "when you receive the letter: only if the letter says so ('nach Zugang', 'nach Erhalt', 'nach Bekanntgabe')"),
          "2": ("letter_date", "from the date of the letter"),
          "3": ("unclear", "the letter does not say")}


# --- asking ------------------------------------------------------------------------


def ask(question: str, parse: Callable[[str], T], hint: str = "") -> T:
    """Ask until the answer makes sense."""
    while True:
        answer = input(f"{question}\n> ").strip()
        try:
            return parse(answer)
        except ValueError as problem:
            print(f"  Sorry: {problem}{' ' + hint if hint else ''}\n")


def choose(question: str, options: dict[str, tuple[str, str]]) -> str:
    lines = "\n".join(f"  {key}  {text}" for key, (_, text) in options.items())

    def parse(answer: str) -> str:
        if answer not in options:
            raise ValueError(f"please type one of {', '.join(options)}.")
        return options[answer][0]

    return ask(f"{question}\n{lines}", parse)


def yes_no(question: str) -> bool:
    def parse(answer: str) -> bool:
        if answer.lower() in ("y", "yes", "j", "ja"):
            return True
        if answer.lower() in ("n", "no", "nein"):
            return False
        raise ValueError("please type y or n.")

    return ask(f"{question}  (y/n)", parse)


def text(answer: str) -> str:
    if not answer:
        raise ValueError("please type something.")
    return answer


def date(answer: str) -> dt.date:
    """05.06.2026, 5.6.2026, 05.06.26 or 2026-06-05."""
    german = re.fullmatch(r"(\d{1,2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{4}|\d{2})", answer)
    iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", answer)
    try:
        if german:
            day, month, year = (int(x) for x in german.groups())
            return dt.date(year + 2000 if year < 100 else year, month, day)
        if iso:
            return dt.date(*(int(x) for x in iso.groups()))
    except ValueError:
        raise ValueError("that date does not exist.") from None
    raise ValueError("please type the date like 05.06.2026.")


def amount(answer: str) -> str:
    if not re.search(r"\d", answer):
        raise ValueError("please type the amount with its digits, e.g. 55,08.")
    return answer


def count(answer: str) -> int:
    if not answer.isdigit() or int(answer) <= 0:
        raise ValueError("please type a whole number, e.g. 2.")
    return int(answer)


# --- one letter ----------------------------------------------------------------------


def interview(letter_id: str) -> dict:
    print(f"\n=== {letter_id} ===  Have the letter (all pages) in front of you.\n")
    answers: dict = {"scope": "key_fields"}
    answers["letter_type"] = choose("What kind of letter is it?", LETTER_TYPES)
    answers["sender"] = ask("Who sent it? The organisation's name as printed, e.g. Techniker Krankenkasse.", text)
    answers["sender_kind"] = choose("Is the sender a public body or a company?", SENDER_KINDS)
    answers["letter_date"] = ask("What is the date of the letter? Type it as printed, e.g. 05.06.2026.", date)

    answers["amounts"] = []
    if yes_no("Does the letter ask you to pay money, or say that you will get money?"):
        while True:
            value = ask("How much? Type it exactly as printed, e.g. 55,08.", amount)
            category = choose("Do you pay it or get it?", MONEY)
            answers["amounts"].append({"amount": value, "category": category})
            if not yes_no("Is there another amount you pay or get?"):
                break

    answers["deadlines"] = []
    print("Deadlines: only for something you have to do. Not a past date, and not the date a change takes effect.")
    if yes_no("Does the letter give a deadline?"):
        while True:
            kind = choose("Is it a date or a time span?", DEADLINE_KINDS)
            if kind == "fixed_date":
                answers["deadlines"].append({"kind": kind, "date": ask("Which date? e.g. 15.01.2027", date)})
            else:
                number = ask("How many? e.g. 2 for 'zwei Wochen'.", count)
                unit = choose("Days, weeks or months?", UNITS)
                start = choose("When does the time span start?", STARTS)
                answers["deadlines"].append({"kind": kind, "count": number, "unit": unit, "starts_from": start})
            if not yes_no("Is there another deadline?"):
                break

    answers["action_needed"] = yes_no("Do you have to do anything because of this letter (pay, reply, send something)?")
    answers["notes"] = input("Anything you want to note? (press Enter to skip)\n> ").strip()
    return answers


def show(answers: dict) -> str:
    lines = [f"  letter type:    {answers['letter_type']}",
             f"  sender:         {answers['sender']} ({answers['sender_kind']})",
             f"  letter date:    {answers['letter_date']:%d.%m.%Y}"]
    for a in answers["amounts"] or [None]:
        lines.append(f"  money:          {a['amount']} ({MONEY['1'][1] if a['category'] == 'pay' else MONEY['2'][1]})" if a else "  money:          none")
    for d in answers["deadlines"] or [None]:
        if d is None:
            lines.append("  deadline:       none")
        elif d["kind"] == "fixed_date":
            lines.append(f"  deadline:       by {d['date']:%d.%m.%Y}")
        else:
            lines.append(f"  deadline:       within {d['count']} {d['unit']}, starting: {d['starts_from']}")
    lines.append(f"  you must act:   {'yes' if answers['action_needed'] else 'no'}")
    return "\n".join(lines)


def save(path: Path, letter_id: str, answers: dict) -> None:
    header = (f"# Answers for {letter_id} (a final letter), filled in with scripts/fill_answers.py on {dt.date.today()}.\n"
              "# Key fields only. To change something, run the helper again or edit this file.\n")
    body = yaml.safe_dump(answers, sort_keys=False, allow_unicode=True, default_flow_style=False)
    report = check(yaml.safe_load(body))
    if report.status() != "ok":  # cannot happen if the questions are right; never save a broken file
        raise RuntimeError(f"the answers do not pass the check: {report.errors or report.missing}")
    path.write_text(header + body, encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("letter", nargs="?", help="a final letter, e.g. L002 (default: the next one not filled in)")
    parser.add_argument("--data", type=Path, default=DATA, help=argparse.SUPPRESS)  # for testing
    parser.add_argument("--split", type=Path, default=SPLIT, help=argparse.SUPPRESS)  # for testing
    args = parser.parse_args()

    split = yaml.safe_load(args.split.read_text(encoding="utf-8")) if args.split.exists() else {}
    final = split.get("final", [])
    if not final:
        print("No final letters yet. Run first:  .venv\\Scripts\\python.exe -m scripts.make_split")
        return 1

    def unfilled(letter_id: str) -> bool:
        path = args.data / letter_id / "answers.yaml"
        if not path.exists():
            return True
        data, problem = load(path)
        return problem is None and is_empty(data)

    if args.letter:
        if args.letter not in final:
            print(f"{args.letter} is not a final letter. This helper is only for: {', '.join(final)}")
            return 1
        letter_id = args.letter
        if not unfilled(letter_id) and not yes_no(f"{letter_id} already has answers. Replace them?"):
            return 0
    else:
        left = [letter_id for letter_id in final if unfilled(letter_id)]
        if not left:
            print("All final letters are filled in. Check them with:  .venv\\Scripts\\python.exe scripts\\check_answers.py")
            return 0
        letter_id = left[0]
        print(f"Next letter: {letter_id} ({len(left)} of {len(final)} still to fill in)")

    try:
        while True:
            answers = interview(letter_id)
            print(f"\nYour answers for {letter_id}:\n{show(answers)}\n")
            if yes_no("Save these answers? (n = start this letter again)"):
                break
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Nothing was saved.")
        return 1

    save(args.data / letter_id / "answers.yaml", letter_id, answers)
    left = sum(unfilled(other) for other in final)
    print(f"Saved {letter_id}. {left} final letter{'s' if left != 1 else ''} left."
          + (" Next time just run the same command again." if left else " All done!"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
