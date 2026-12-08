"""A Markdown report on extraction and chunking for one collection."""

from __future__ import annotations

import statistics
from typing import Any

from .model import Chunk

_TINY = 150


def chunk_problems(c: Chunk, max_chars: int) -> list[str]:
    """Reasons a chunk may retrieve badly, worst first."""
    out = []
    body = c.text[c.overlap_chars :]
    if c.oversize:
        out.append("oversize clause or table")
    elif len(c.text) > max_chars * 1.25:
        out.append("over the size limit")
    if c.kind == "contents":
        out.append("table of contents")
    if len(body) < _TINY:
        out.append("tiny")
    if not c.section:
        out.append("no section")
    letters = sum(ch.isalpha() for ch in body)
    if body and letters / len(body) < 0.55 and not c.tables:
        out.append("mostly non-letters")
    words = [w for w in body.split() if any(ch.isalnum() for ch in w)]
    if len(words) > 20 and sum(len(w) == 1 for w in words) / len(words) > 0.3:
        out.append("broken words")
    return out


def _excerpt(text: str, n: int = 160) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= n else flat[: n - 3] + "..."


def render(
    collection: str,
    manifest: dict[str, Any],
    stats: dict[str, dict[str, Any]],
    chunks: dict[str, list[Chunk]],
    max_chars: int,
    worst: int = 12,
) -> str:
    lines = [f"# Extraction and chunking report: {collection}", ""]
    failed = [d for d in manifest["documents"] if "error" in d]
    if failed:
        lines += ["## Not fetched", ""]
        lines += [f"- `{d['id']}`: {d['error']}" for d in failed]
        lines.append("")

    lines += [
        "## Per document",
        "",
        "| Document | Pages | Tables kept | Boxes ignored | Heading lines | Lines removed"
        " | Unreadable lines | Chunks | Median chars | Max chars | Oversize | Tiny"
        " | Problem chunks |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    total = 0
    for doc, cs in chunks.items():
        st = stats[doc]
        sizes = [len(c.text) for c in cs] or [0]
        probs = [c for c in cs if chunk_problems(c, max_chars)]
        total += len(cs)
        lines.append(
            f"| `{doc}` | {st['pages']} | {st['tables_kept']} | "
            f"{st['tables_dropped_one_column']} | {st['heading_lines']} | "
            f"{st['boilerplate_lines_removed']} | {st.get('unreadable_lines', 0)} | "
            f"{len(cs)} | {int(statistics.median(sizes))} | "
            f"{max(sizes)} | {sum(c.oversize for c in cs)} | "
            f"{sum(len(c.text) < _TINY for c in cs)} | {len(probs)} |"
        )
    lines += ["", f"Total chunks: {total}.", ""]

    scored = []
    for cs in chunks.values():
        for c in cs:
            p = chunk_problems(c, max_chars)
            if p:
                scored.append((len(p), len(c.text), c, p))
    scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
    lines += [f"## Worst chunks (top {worst} of {len(scored)} flagged)", ""]
    for _, _, c, p in scored[:worst]:
        pages = f"p{c.page_start}" + (f"-{c.page_end}" if c.page_end != c.page_start else "")
        lines += [
            f"- `{c.document}` #{c.index}, {pages}, {len(c.text)} chars, {', '.join(p)}",
            f"  - section: {c.section or '(none)'}",
            f"  - text: {_excerpt(c.text)}",
        ]
    lines.append("")
    return "\n".join(lines)
