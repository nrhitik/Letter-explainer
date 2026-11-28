"""Build the search index over the downloaded background pages.

Cuts every page in knowledge/pages/ into passages and turns each passage into
an embedding with the local search model (embeddinggemma). Saved in
knowledge/index/ (git-ignored). Run again after scripts.fetch_sources.

Usage (from the project folder):
    .venv\\Scripts\\python.exe -m scripts.build_index
"""

from __future__ import annotations

import sys
from collections import Counter

from letter_explainer.knowledge import build_index, load_passages


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    passages = load_passages()
    by_topic = Counter(p.topic for p in passages)
    print(f"{len(passages)} passages from {len({p.page_id for p in passages})} pages "
          f"({', '.join(f'{topic} {n}' for topic, n in sorted(by_topic.items()))})")
    seconds = build_index(passages)
    print(f"Index built in {seconds:.0f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
