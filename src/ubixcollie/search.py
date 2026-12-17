"""Hybrid search: by meaning (vectors) and by exact terms (full text), merged by rank.

Meaning-only search blurs the terms that matter most in policies and manuals: a rating
like "BBB-", a limit like "15%", an error code. Keyword search finds those but misses a
question worded differently from the text. Both run, and their ranked lists are merged
with reciprocal rank fusion: each result scores the sum of weight / (60 + rank) over the
lists it appears in.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal, Protocol

from .embed import Embedder

Mode = Literal["hybrid", "vector", "keyword"]
RRF_K = 60
# How much each list counts in the fusion. Equal since keyword ranking weighs how rare
# each word is: on evals/policy-docs.jsonl (51 questions) equal weights found the most
# passages in the top 5 (0.94); half weight for keyword, needed with the earlier ranking,
# found fewer. See docs/search.md.
WEIGHTS = {"vector": 1.0, "keyword": 1.0}


@dataclass(frozen=True)
class Hit:
    """One passage and its citation."""

    document: str
    chunk: int
    title: str
    source: str
    section: str
    page_start: int
    page_end: int
    text: str
    score: float = 0.0
    ranks: dict[str, int] = field(default_factory=dict)
    # Cosine similarity of the passage to the question, when search by meaning found it.
    similarity: float | None = None

    def citation(self) -> dict[str, Any]:
        pages = f"{self.page_start}" + (
            f"-{self.page_end}" if self.page_end != self.page_start else ""
        )
        return {
            "document": self.document,
            "title": self.title,
            "section": self.section,
            "pages": pages,
            "source": self.source,
        }


class Store(Protocol):
    """access: the caller's keys; None means every document (trusted tools only)."""

    def vector_search(
        self,
        collection: str,
        model: str,
        vector: list[float],
        limit: int,
        access: Sequence[str] | None = (),
    ) -> list[Hit]: ...

    def keyword_search(
        self, collection: str, query: str, limit: int, access: Sequence[str] | None = ()
    ) -> list[Hit]: ...


def fuse(
    lists: dict[str, Sequence[Hit]], k: int = RRF_K, weights: dict[str, float] | None = None
) -> list[Hit]:
    """Merge ranked lists by weighted reciprocal rank fusion; ties keep first-seen order."""
    weights = WEIGHTS if weights is None else weights
    scores: dict[tuple[str, int], float] = {}
    first: dict[tuple[str, int], Hit] = {}
    ranks: dict[tuple[str, int], dict[str, int]] = {}
    sims: dict[tuple[str, int], float] = {}
    for name, hits in lists.items():
        for rank, h in enumerate(hits, start=1):
            key = (h.document, h.chunk)
            scores[key] = scores.get(key, 0.0) + weights.get(name, 1.0) / (k + rank)
            first.setdefault(key, h)
            ranks.setdefault(key, {})[name] = rank
            if h.similarity is not None:
                sims[key] = h.similarity
    order = sorted(scores, key=lambda key: -scores[key])
    return [
        replace(first[key], score=scores[key], ranks=ranks[key], similarity=sims.get(key))
        for key in order
    ]


def search(
    store: Store,
    embedder: Embedder,
    collection: str,
    query: str,
    *,
    limit: int = 5,
    mode: Mode = "hybrid",
    depth: int = 30,
    access: Iterable[str] | Literal["all"] = (),
) -> list[Hit]:
    """The best passages for a query. depth is how many each method contributes.

    access is the caller's keys: a document with keys is searched only if the caller holds
    one of them. The default, no keys, sees only documents without keys. "all" sees
    everything and is for trusted tools such as the command line and evals.
    """
    query = query.strip()
    if not query:
        return []
    if isinstance(access, str) and access != "all":
        raise TypeError(f"access takes a list of keys, not the string {access!r}")
    keys = None if access == "all" else sorted(set(access))
    lists: dict[str, Sequence[Hit]] = {}
    if mode in ("hybrid", "vector"):
        (vector,) = embedder.embed([query], query=True)
        lists["vector"] = store.vector_search(collection, embedder.model, vector, depth, keys)
    if mode in ("hybrid", "keyword"):
        lists["keyword"] = store.keyword_search(collection, query, depth, keys)
    return fuse(lists)[:limit]
