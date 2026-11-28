"""Search the downloaded background pages: the "retrieval" in RAG.

  passages  each page is cut into passages of about 180 words, each knowing its
            page title, heading and link
  keywords  BM25, the classic keyword ranking: rare words that a passage
            contains often count most
  meaning   every passage is turned into a list of numbers (an "embedding") by
            a small local model, embeddinggemma; a question is turned into
            numbers the same way, and passages whose numbers point the same way
            mean similar things, even in other words or another language
  both      the two rankings are merged by reciprocal rank fusion: a passage
            near the top of either list ends up near the top

Passages about other kinds of letters are left out: a health insurance letter
never gets Rundfunkbeitrag pages. Everything runs on this computer.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import ollama

ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / "knowledge" / "pages"
INDEX = ROOT / "knowledge" / "index"
EMBEDDING_MODEL = "embeddinggemma"
MAX_WORDS = 180  # passage length
MIN_WORDS = 8  # shorter pieces are leftovers such as link lists
FUSION_K = 60  # the usual constant of reciprocal rank fusion
ALWAYS = ("any", "deadlines")  # topics that fit every letter

# embeddinggemma was trained with these prompts in front of queries and documents
QUERY_PROMPT = "task: search result | query: "
DOCUMENT_PROMPT = "title: {title} | text: "

STOPWORDS = set("""
der die das den dem des ein eine einen einem einer eines und oder aber auch als am an auf aus bei bis da damit dass
durch für gegen hat haben hier ich ihr ihre ihren ihrem ihnen im in ist kann können mit muss müssen nach nicht noch nur
ob sich sie sind so über um unter vom von vor wann was weil wenn werden wie wir wird wo zu zum zur
a an and are as at be by can do does for from have how i if in is it my of on or the this to was what when who will with you your
""".split())


class KnowledgeError(RuntimeError):
    """The background pages or the search model are missing."""


@dataclass(frozen=True)
class Passage:
    id: str  # "<page id>#<number>"
    page_id: str
    url: str
    title: str
    heading: str
    text: str
    topic: str


# --- passages ------------------------------------------------------------------------------


def _split_long(paragraph: str) -> list[str]:
    """A paragraph longer than a passage is split between sentences."""
    sentences, parts, current = re.split(r"(?<=[.!?])\s+", paragraph), [], []
    for sentence in sentences:
        if current and len(" ".join(current + [sentence]).split()) > MAX_WORDS:
            parts.append(" ".join(current))
            current = []
        current.append(sentence)
    if current:
        parts.append(" ".join(current))
    return parts


LAW_NAMES = {"sgb_10": "SGB X", "sgb_5": "SGB V", "sgb_4": "SGB IV", "bgb": "BGB", "vwvfg": "VwVfG", "ao_1977": "AO",
             "sgg": "SGG", "vwgo": "VwGO"}


def short_title(page: dict) -> str:
    """Law pages: "Sozialgesetzbuch (SGB) Fünftes Buch (V) - ... § 10 Familienversicherung" -> "§ 10 Familienversicherung (SGB V)"."""
    title = re.sub(r"\s+-\s+Einzelnorm$", "", page["title"])
    law = re.search(r"gesetze-im-internet\.de/([^/]+)/", page["url"])
    if law and "§" in title:
        title = title[title.index("§"):] + (f" ({LAW_NAMES[law.group(1)]})" if law.group(1) in LAW_NAMES else "")
    return title


def passages_of(page: dict) -> list[Passage]:
    title = short_title(page)
    passages = []
    for section in page["sections"]:
        pieces = [part for paragraph in section["text"].split("\n") for part in _split_long(paragraph)]
        chunk: list[str] = []
        for piece in pieces + [None]:  # None: flush the last chunk
            if piece is not None and (not chunk or len(" ".join(chunk + [piece]).split()) <= MAX_WORDS):
                chunk.append(piece)
                continue
            text = "\n".join(chunk)
            if len(text.split()) >= MIN_WORDS:
                passages.append(Passage(f"{page['id']}#{len(passages) + 1}", page["id"], page["url"], title,
                                        section["heading"], text, page["topic"]))
            chunk = [piece] if piece is not None else []
    return passages


def load_passages(folder: Path = PAGES) -> list[Passage]:
    pages = sorted(folder.glob("*.json"))
    if not pages:
        raise KnowledgeError("No background pages yet. Run:  .venv\\Scripts\\python.exe -m scripts.fetch_sources")
    return [p for path in pages for p in passages_of(json.loads(path.read_text(encoding="utf-8")))]


# --- keywords: BM25 --------------------------------------------------------------------------


def _stem(word: str) -> str:
    """A very light German stemmer: 'Fristen', 'Frist' -> 'frist'."""
    for suffix in ("ungen", "ung", "en", "er", "es", "e", "n", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def tokens(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-zäöüß0-9]+", text.lower()) if w not in STOPWORDS and len(w) > 1]


class BM25:
    def __init__(self, documents: Sequence[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.counts = [Counter(doc) for doc in documents]
        self.lengths = np.array([len(doc) for doc in documents], dtype=float)
        self.average = float(self.lengths.mean()) if len(documents) else 0.0
        frequency = Counter(word for doc in documents for word in set(doc))
        n = len(documents)
        self.idf = {word: math.log(1 + (n - df + 0.5) / (df + 0.5)) for word, df in frequency.items()}

    def scores(self, query: Iterable[str]) -> np.ndarray:
        result = np.zeros(len(self.counts))
        for word in set(query):
            idf = self.idf.get(word)
            if idf is None:
                continue
            tf = np.array([counts[word] for counts in self.counts], dtype=float)
            result += idf * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.lengths / self.average))
        return result


# --- meaning: embeddings ---------------------------------------------------------------------


def embed(texts: Sequence[str], model: str = EMBEDDING_MODEL, batch: int = 16) -> np.ndarray:
    """Unit-length embeddings, one row per text."""
    rows = []
    try:
        for start in range(0, len(texts), batch):
            rows += ollama.embed(model=model, input=list(texts[start:start + batch])).embeddings
    except ConnectionError as exc:
        raise KnowledgeError("Cannot reach Ollama. Is the Ollama app running?") from exc
    except ollama.ResponseError as exc:
        raise KnowledgeError(f"The search model is not available ({exc.error}). Run:  ollama pull {model}") from exc
    vectors = np.array(rows, dtype=np.float32)
    return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)


def document_text(passage: Passage) -> str:
    heading = f"{passage.heading}. " if passage.heading and passage.heading != passage.title else ""
    return DOCUMENT_PROMPT.format(title=passage.title) + heading + passage.text


# --- the index -------------------------------------------------------------------------------


def build_index(passages: Sequence[Passage], folder: Path = INDEX, model: str = EMBEDDING_MODEL) -> float:
    """Embed every passage and save them. Returns the seconds it took."""
    started = time.perf_counter()
    vectors = embed([document_text(p) for p in passages], model)
    folder.mkdir(parents=True, exist_ok=True)
    np.save(folder / "embeddings.npy", vectors)
    (folder / "passages.json").write_text(json.dumps([asdict(p) for p in passages], ensure_ascii=False, indent=1),
                                          encoding="utf-8")
    (folder / "meta.json").write_text(json.dumps({"model": model, "passages": len(passages)}), encoding="utf-8")
    return time.perf_counter() - started


@dataclass(frozen=True)
class Hit:
    passage: Passage
    score: float  # fused score: higher is better
    keyword_rank: int | None  # 1 = best by keywords; None = no keyword in common
    meaning_rank: int


class KnowledgeBase:
    def __init__(self, passages: Sequence[Passage], vectors: np.ndarray, model: str = EMBEDDING_MODEL):
        self.passages, self.vectors, self.model = list(passages), vectors, model
        self.bm25 = BM25([tokens(f"{p.title} {p.heading} {p.text}") for p in self.passages])

    @classmethod
    def load(cls, folder: Path = INDEX) -> "KnowledgeBase":
        if not (folder / "embeddings.npy").exists():
            raise KnowledgeError("No search index yet. Run:  .venv\\Scripts\\python.exe -m scripts.build_index")
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        passages = [Passage(**p) for p in json.loads((folder / "passages.json").read_text(encoding="utf-8"))]
        return cls(passages, np.load(folder / "embeddings.npy"), meta["model"])

    def search(self, query: str, k: int = 5, topic: str | None = None, method: str = "both") -> list[Hit]:
        """The k best passages. topic: a letter type, to leave out passages about other kinds of letters."""
        allowed = np.array([topic in (None, "other") or p.topic in (topic, *ALWAYS) for p in self.passages])
        keyword = self.bm25.scores(tokens(query))
        meaning = self.vectors @ embed([QUERY_PROMPT + query], self.model)[0]

        def ranks(scores: np.ndarray, needs_score: bool) -> dict[int, int]:
            order = [i for i in np.argsort(-scores) if allowed[i] and (scores[i] > 0 or not needs_score)]
            return {i: rank for rank, i in enumerate(order, 1)}

        keyword_ranks, meaning_ranks = ranks(keyword, needs_score=True), ranks(meaning, needs_score=False)
        fused = {}
        for i in meaning_ranks:
            parts = {"keywords": [keyword_ranks.get(i)], "meaning": [meaning_ranks[i]],
                     "both": [keyword_ranks.get(i), meaning_ranks[i]]}[method]
            score = sum(1 / (FUSION_K + r) for r in parts if r is not None)
            if score > 0:
                fused[i] = score
        best = sorted(fused, key=lambda i: -fused[i])[:k]
        return [Hit(self.passages[i], fused[i], keyword_ranks.get(i), meaning_ranks[i]) for i in best]
