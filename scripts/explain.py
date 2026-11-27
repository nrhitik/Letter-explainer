"""Analyse one letter end to end and show the result.

This prints the letter's facts, so it shows letter content: use it on the
made-up letters, or run it yourself on your own letters. It also saves every
page with the quoted passages highlighted, one colour per kind of fact, to
outputs/explain/.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.explain samples\\generated\\rundfunk_01\\photo.jpg --state TH
    .venv\\Scripts\\python.exe -m scripts.explain data\\Letter\\L003 --state TH --received 2026-11-24
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections import defaultdict
from pathlib import Path

from letter_explainer import deadlines
from letter_explainer.config import LLM_MODEL
from letter_explainer.evidence import draw_highlights, line_boxes
from letter_explainer.loading import letter_files
from letter_explainer.pipeline import analyze_letter
from letter_explainer.synthetic import save_jpg

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "outputs" / "explain"

# Highlight colour per kind of fact (BGR)
COLORS = {
    "sender": (160, 160, 160),
    "letter_date": (230, 160, 40),
    "references": (200, 90, 200),
    "amounts": (0, 165, 255),
    "deadlines": (60, 60, 230),
    "actions": (80, 190, 60),
}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", type=Path, help="page files in order, or one letter folder")
    parser.add_argument("--model", default=LLM_MODEL)
    parser.add_argument("--state", choices=sorted(deadlines.STATES), help="your Bundesland, for public holidays")
    parser.add_argument("--received", type=dt.date.fromisoformat, help="date you received the letter, YYYY-MM-DD")
    args = parser.parse_args()

    files = letter_files(args.paths[0]) if len(args.paths) == 1 and args.paths[0].is_dir() else args.paths
    analysis = analyze_letter(files, args.model)
    f = analysis.fields

    print(f"Reading {analysis.seconds['reading']}s, extraction {analysis.seconds['extraction']}s ({args.model})\n")
    print(f"Type:      {f.letter_type} ({f.sender_kind})")
    print(f"Sender:    {f.sender.value}")
    print(f"Date:      {analysis.letter_date or f'not a valid date: {f.letter_date.value!r}'}")
    print(f"Reminder:  {'yes, found: ' + ', '.join(analysis.reminder_terms) if analysis.is_reminder else 'no'}")
    for r in f.references:
        print(f"Reference: {r.label}: {r.value}")
    for a in f.amounts:
        print(f"Amount:    {a.amount} [{a.category}] {a.meaning}")
    safe_dates = []
    for d in f.deadlines:
        when = d.date if d.kind == "fixed_date" else f"{d.count} {d.unit} from {d.starts_from}"
        print(f"Deadline:  {when}: {d.task}")
        if args.state:
            result = deadlines.calculate(d, analysis.letter_date, f.sender_kind, args.state, args.received)
            if result.problem:
                print(f"           cannot calculate: {result.problem}")
            else:
                print(f"           due {deadlines.show(result.due)}, safe: act by {deadlines.show(result.safe)}")
                for step in result.steps:
                    print(f"             - {step}")
                safe_dates.append(result.safe)
    if args.state:
        level = deadlines.urgency(f.action_needed, analysis.is_reminder, safe_dates, dt.date.today())
        print(f"Urgency:   {level}")
    print(f"Action:    {'needed' if f.action_needed else 'none'}")
    for a in f.actions:
        print(f"  - {a.value}")
    for iban in analysis.ibans:
        state = "checksum OK" if iban.valid else "checksum FAILED (misread or not a real IBAN)"
        print(f"IBAN:      {iban.iban}  {state}{', fixed 0/O mix-up' if iban.corrected else ''}")
    print(f"\nSummary: {f.summary}\n")

    print("Evidence (is each quote really in the letter?)")
    for ev in analysis.evidence:
        score = f"{ev.match.score:.0f}" if ev.match else "-"
        print(f"  {ev.field:16} {ev.status:10} score {score:>3}   {ev.quote[:70]!r}")

    # Highlighted pages
    boxes: dict[tuple[int, tuple[int, int, int]], list] = defaultdict(list)
    for ev in analysis.evidence:
        if ev.match:
            color = COLORS[ev.field.split("[")[0]]
            for page, box in line_boxes(ev.match.words):
                boxes[(page, color)].append(box)
    out_dir = OUTPUT_DIR / (files[0].parent.name + "_" + files[0].stem)
    out_dir.mkdir(parents=True, exist_ok=True)
    for page in analysis.document.pages:
        image = page.image
        for (page_index, color), page_boxes in boxes.items():
            if page_index == page.index:
                image = draw_highlights(image, page_boxes, color)
        save_jpg(image, out_dir / f"page{page.index + 1}.jpg")
    print(f"\nHighlighted pages saved to {out_dir.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
