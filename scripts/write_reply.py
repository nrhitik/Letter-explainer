"""Draft a German reply to one letter, from the command line.

This prints the draft, which contains letter content: use it on the made-up
letters, or run it yourself on your own letters.

Purposes: more_time, object, question, instalments, documents, other

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.write_reply samples\\generated\\rundfunk_01\\photo.jpg --purpose more_time
    .venv\\Scripts\\python.exe -m scripts.write_reply samples\\generated\\rundfunk_01\\photo.jpg --purpose instalments --note "I can pay 20 euros a month"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from letter_explainer import reply
from letter_explainer.config import LLM_MODEL
from letter_explainer.loading import letter_files
from letter_explainer.pipeline import analyze_letter


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="+", type=Path, help="page files in order, or one letter folder")
    parser.add_argument("--purpose", required=True, choices=list(reply.PURPOSES))
    parser.add_argument("--note", default="", help="what the reply should say, in English")
    parser.add_argument("--references", action="store_true", help="put every reference number in the subject line")
    parser.add_argument("--model", default=LLM_MODEL)
    args = parser.parse_args()

    files = letter_files(args.paths[0]) if len(args.paths) == 1 and args.paths[0].is_dir() else args.paths
    analysis = analyze_letter(files, args.model)
    f = analysis.fields
    draft = reply.write_reply(analysis, args.purpose, args.note, f.references if args.references else [], model=args.model)
    print(draft.letter)
    print(f"\n--- In English (subject: {draft.subject_english}) ---\n{draft.english}")
    if draft.unchecked_numbers:
        print(f"\nCheck these numbers, they are not in your note: {', '.join(draft.unchecked_numbers)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
