"""Measure retrieval: did search return the passage a question needs?

An eval file (``evals/<collection>.jsonl``) has one question per line::

    {"id": "q1", "question": "...", "document": "doc-id", "section": "part of the
     section path", "value": "an exact string the passage must contain"}

``section`` and ``value`` are optional. A result matches when it comes from the expected
document and its section path contains ``section`` (ignoring case). Scores, per search
mode:

- hit@1: the first result matches.
- hit@k: a match is among the first k (the retrieval rate).
- MRR: the mean of 1 / rank of the first match (0 when none).
- value@k: for questions with a value, a matching result contains it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .embed import Embedder
from .search import Hit, Mode, Store, search


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    document: str
    section: str = ""
    value: str = ""


def load_questions(path: Path) -> list[Question]:
    out = []
    for n, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        try:
            raw = json.loads(line)
            raw.setdefault("id", f"line-{n}")
            out.append(Question(**raw))
        except (TypeError, ValueError, AttributeError) as e:
            raise ValueError(f"{path}:{n}: {e}") from None
    ids = [q.id for q in out]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{path}: duplicate question ids")
    return out


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def matches(q: Question, h: Hit) -> bool:
    return h.document == q.document and _flat(q.section) in _flat(h.section)


def score(
    store: Store,
    embedder: Embedder,
    collection: str,
    questions: list[Question],
    *,
    k: int = 5,
    modes: tuple[Mode, ...] = ("vector", "keyword", "hybrid"),
) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for mode in modes:
        ranks: dict[str, int] = {}
        values: dict[str, bool] = {}
        for q in questions:
            hits = search(store, embedder, collection, q.question, limit=k, mode=mode, access="all")
            good = [i for i, h in enumerate(hits, start=1) if matches(q, h)]
            ranks[q.id] = good[0] if good else 0
            if q.value:
                values[q.id] = any(_flat(q.value) in _flat(h.text) for h in hits if matches(q, h))
        n = len(questions) or 1
        results[mode] = {
            "hit@1": sum(r == 1 for r in ranks.values()) / n,
            f"hit@{k}": sum(r > 0 for r in ranks.values()) / n,
            "mrr": sum(1 / r for r in ranks.values() if r) / n,
            f"value@{k}": (sum(values.values()) / len(values)) if values else None,
            "ranks": ranks,
        }
    return results


def render(results: dict[str, Any], k: int) -> str:
    lines = [f"| Mode | hit@1 | hit@{k} | MRR | value@{k} |", "|---|---|---|---|---|"]
    for mode, r in results.items():
        value = r[f"value@{k}"]
        lines.append(
            f"| {mode} | {r['hit@1']:.2f} | {r[f'hit@{k}']:.2f} | {r['mrr']:.2f} | "
            f"{'n/a' if value is None else f'{value:.2f}'} |"
        )
    return "\n".join(lines)
