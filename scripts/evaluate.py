"""Measure how accurate the tool is, against hand-written correct answers.

Which letters (listed in data/split.yaml):
  (default)             the build letters
  --set check           the check letters: the first half of the test letters
  --set final --final   the final letters, only once you have stopped changing
                        the tool. Every run on check or final letters is logged in
                        outputs/eval/test_runs.log, so the README can say how often
                        they were used.
  --samples             the made-up letters (answers in samples/answers/), read from
                        one generated image variant (--variant, default "photo")

--repeat N scores the same letters N times. The model does not always give the
same answer, so this shows how much the scores move: average (lowest-highest).

For real letters it prints scores and field names only, never letter content.
The tool's full answers are saved for you locally in outputs/eval/<run>/; that
folder is git-ignored and, for real letters, contains letter content.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.evaluate
    .venv\\Scripts\\python.exe -m scripts.evaluate --samples
    .venv\\Scripts\\python.exe -m scripts.evaluate --model gemma3:12b
    .venv\\Scripts\\python.exe -m scripts.evaluate --set check
    .venv\\Scripts\\python.exe -m scripts.evaluate --set final --final --repeat 3
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

import yaml

from letter_explainer.answers import check, load
from letter_explainer.config import LLM_MODEL
from letter_explainer.extraction import ExtractionError
from letter_explainer.loading import letter_files
from letter_explainer.pipeline import analyze_letter
from letter_explainer.scoring import compare, failed, letter_line, spread_table, summarize, summary_table

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "Letter"
SPLIT = ROOT / "data" / "split.yaml"
SAMPLES = ROOT / "samples"
OUTPUT = ROOT / "outputs" / "eval"


def sample_letters(variant: str) -> list[tuple[str, list[Path], Path]]:
    suffix = ".pdf" if variant in ("scanned", "digital") else ".jpg"
    items = []
    for answers in sorted((SAMPLES / "answers").glob("*.yaml")):
        image = SAMPLES / "generated" / answers.stem / f"{variant}{suffix}"
        if not image.exists():
            raise SystemExit("Made-up images missing. Run first:  .venv\\Scripts\\python.exe -m scripts.make_test_images")
        items.append((answers.stem, [image], answers))
    return items


def real_letters(which: str) -> list[tuple[str, list[Path], Path]]:
    if not SPLIT.exists():
        raise SystemExit("No split yet. Run first:  .venv\\Scripts\\python.exe -m scripts.make_split")
    names = yaml.safe_load(SPLIT.read_text(encoding="utf-8"))[which]
    return [(name, letter_files(DATA / name), DATA / name / "answers.yaml") for name in names]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--set", choices=["build", "check", "final"], default="build", help="which real letters")
    parser.add_argument("--final", action="store_true", help="needed for --set final")
    parser.add_argument("--samples", action="store_true", help="use the made-up letters instead")
    parser.add_argument("--variant", default="photo", help="image variant for --samples, e.g. clean, photo, sideways")
    parser.add_argument("--model", default=LLM_MODEL)
    parser.add_argument("--repeat", type=int, default=1, help="score the same letters this many times")
    args = parser.parse_args()

    if args.set == "final" and not args.final and not args.samples:
        print("The final letters are for the final measurement only. If you have stopped changing the tool, add --final.")
        return 1
    if args.repeat < 1:
        print("--repeat must be 1 or more.")
        return 1

    run_name = "samples" if args.samples else args.set
    items = sample_letters(args.variant) if args.samples else real_letters(args.set)
    print(f"Scoring {len(items)} {run_name} letters with {args.model}" + (f", {args.repeat} times" if args.repeat > 1 else "") + "\n")

    ready, skipped = [], []  # the answer files are checked once, before any run
    for letter, files, answers_path in items:
        expected, problem = load(answers_path) if answers_path.exists() else (None, "missing")
        status = problem or check(expected).status()
        if status != "ok":
            print(f"{letter}: skipped, answers are {status} (run scripts\\check_answers.py)")
            skipped.append(letter)
        else:
            ready.append((letter, files, expected))
    if not ready:
        print("\nNothing to score yet.")
        return 1

    runs = []  # one (summary, per-letter scores, predictions) per run
    for number in range(1, args.repeat + 1):
        if args.repeat > 1:
            print(f"\n=== Run {number} of {args.repeat} ===")
        scores, predictions = [], {}
        for letter, files, expected in ready:
            try:
                analysis = analyze_letter(files, args.model)
            except ExtractionError as exc:  # our own messages, which never contain letter text
                print(f"{letter}: the tool failed ({exc})")
                scores.append(failed(letter, expected))
                continue
            except Exception as exc:  # anything else: the kind of error only
                print(f"{letter}: the tool failed ({type(exc).__name__})")
                scores.append(failed(letter, expected))
                continue
            score = compare(letter, expected, analysis)
            scores.append(score)
            predictions[letter] = {
                "fields": analysis.fields.model_dump(),
                "evidence": {ev.field: ev.status for ev in analysis.evidence},
            }
            print(letter_line(score), flush=True)
        summary = summarize(scores)
        print("\n" + summary_table(summary))
        runs.append((summary, scores, predictions))

    if args.repeat > 1:
        print("\n" + spread_table([summary for summary, _, _ in runs]))

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = OUTPUT / f"{stamp}_{run_name}_{args.model.replace(':', '-')}"
    folder.mkdir(parents=True, exist_ok=True)
    run = {"run_at": stamp, "letters": run_name, "variant": args.variant if args.samples else None, "model": args.model,
           "repeat": args.repeat, "skipped": skipped}
    first_summary, first_scores, first_predictions = runs[0]
    saved = {
        **run,
        "summary": first_summary,  # run 1, as before
        "per_letter": [s.as_dict() for s in first_scores],
        "runs": [{"summary": summary, "per_letter": [s.as_dict() for s in scores]} for summary, scores, _ in runs],
    }
    (folder / "summary.json").write_text(json.dumps(saved, indent=2), encoding="utf-8")
    (folder / "predictions.json").write_text(json.dumps(first_predictions, indent=2, ensure_ascii=False), encoding="utf-8")
    for number, (_, _, predictions) in enumerate(runs[1:], start=2):
        (folder / f"predictions_run{number}.json").write_text(json.dumps(predictions, indent=2, ensure_ascii=False), encoding="utf-8")
    if args.set in ("check", "final") and not args.samples:
        with (OUTPUT / "test_runs.log").open("a", encoding="utf-8") as log:
            log.write(f"{stamp} set={args.set} model={args.model} repeat={args.repeat} "
                      f"letters={first_summary['letters']} skipped={len(skipped)}\n")
    print(f"\nSaved to {folder.relative_to(ROOT)} (summary.json: scores; predictions*.json: the tool's answers, local only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
