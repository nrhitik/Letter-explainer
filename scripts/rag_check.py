"""Measure the background search on the made-up questions in knowledge/questions.yaml.

For each search method (keywords only, meaning only, both), it counts how
often a page that answers the question is the first result, in the first 3,
and in the first 5.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.rag_check
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

from letter_explainer.knowledge import KnowledgeBase

QUESTIONS = Path(__file__).resolve().parents[1] / "knowledge" / "questions.yaml"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    kb = KnowledgeBase.load()
    print(f"{len(questions)} questions, {len(kb.passages)} passages\n")
    print(f"{'method':10} {'first':>7} {'top 3':>7} {'top 5':>7}")
    misses = {}
    for method in ("keywords", "meaning", "both"):
        hits = {1: 0, 3: 0, 5: 0}
        for q in questions:
            pages = [hit.passage.page_id for hit in kb.search(q["question"], k=5, topic=q["topic"], method=method)]
            for n in hits:
                hits[n] += any(page in q["pages"] for page in pages[:n])
            if method == "both" and not any(page in q["pages"] for page in pages[:3]):
                misses[q["question"]] = pages[:3]
        print(f"{method:10}" + "".join(f"{hits[n]:>4}/{len(questions):<3}" for n in (1, 3, 5)))
    if misses:
        print("\nNot in the top 3 with both methods:")
        for question, pages in misses.items():
            print(f"  {question}\n    got: {', '.join(pages)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
