"""PDF to page text, keeping the structure the chunker needs.

Each page becomes plain text, one line per line of the PDF, with three kinds of markup:

- ``# `` before a line set larger than the body text, ``## `` before a line set wholly
  in bold. These are heading candidates; the chunker decides what they are.
- ``[table]`` ... ``[/table]`` around a table that pdfplumber detected from ruling lines,
  one row per line with cells separated by `` | ``.
- Lines repeated at the top or bottom of most pages (running headers and footers) and
  bare page numbers are removed.

The same markup is what a Markdown document already looks like, so Markdown can be fed
to the chunker without this step.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pdfplumber

from .model import TABLE_CLOSE, TABLE_OPEN, Page

_HEADING_MAX_CHARS = 90
_BOLD = re.compile(r"bold|black|heavy|semibold|demi", re.IGNORECASE)
_PAGE_NUMBER = re.compile(r"^(page\s*)?[#ivx]+(\s*(of|/)\s*#+)?$|^-\s*#+\s*-$", re.IGNORECASE)
_BLANK_PAGE = re.compile(r"^\(?\s*this page (is )?(left )?(intentionally )?(left )?blank", re.I)
_EDGE_LINES = (2, 3)  # lines checked for running headers (top) and footers (bottom)
_CID = re.compile(r"\(cid:\d+\)")
# A line ending in one of these words is a sentence that wraps, not a heading.
_RUNS_ON = re.compile(r"(,|\b(the|of|and|or|for|to|in|a|an|with|by|on|that|which))$", re.I)


@dataclass
class ExtractStats:
    pages: int = 0
    chars: int = 0
    tables_kept: int = 0
    tables_dropped_one_column: int = 0
    heading_lines: int = 0
    boilerplate_lines_removed: int = 0
    unreadable_lines: int = 0
    empty_pages: list[int] = field(default_factory=list)


@dataclass
class Extracted:
    document: str
    pages: list[Page]
    stats: ExtractStats


def _norm(line: str, digits: bool) -> str:
    """Comparison key for a line; with digits=False every number reads the same."""
    text = line.lstrip("# ").strip().lower()
    if not digits:
        text = re.sub(r"\d+", "#", text)
    return re.sub(r"\s+", " ", text)


def _inside(obj: dict[str, Any], boxes: list[tuple[float, float, float, float]]) -> bool:
    cx = (obj["x0"] + obj["x1"]) / 2
    cy = (obj["top"] + obj["bottom"]) / 2
    return any(x0 <= cx <= x1 and top <= cy <= bottom for x0, top, x1, bottom in boxes)


def _render_table(rows: list[list[str | None]]) -> list[str]:
    out = []
    for row in rows:
        cells = [re.sub(r"\s+", " ", c).strip() for c in row if c is not None]
        cells = [c for c in cells if c]
        if cells:
            out.append(" | ".join(cells))
    return out


def _body_size(pdf: Any) -> float:
    sizes: Counter[float] = Counter()
    for page in pdf.pages:
        for c in page.chars:
            sizes[round(c["size"] * 2) / 2] += 1
    return sizes.most_common(1)[0][0] if sizes else 0.0


def _page_items(page: Any, body: float, stats: ExtractStats) -> list[tuple[float, str]]:
    """(top, line) pairs for one page: text lines with heading marks, and rendered tables."""
    items: list[tuple[float, str]] = []
    boxes: list[tuple[float, float, float, float]] = []
    for table in page.find_tables():
        rows = table.extract()
        if not rows or max(len(r) for r in rows) < 2:
            # A box drawn around ordinary text, not a table: leave its text in the flow.
            stats.tables_dropped_one_column += 1
            continue
        lines = _render_table(rows)
        if not lines:
            continue
        boxes.append(table.bbox)
        stats.tables_kept += 1
        top = table.bbox[1]
        items.append((top, "\n".join([TABLE_OPEN, *lines, TABLE_CLOSE])))

    text_page = page.filter(lambda o: not _inside(o, boxes)) if boxes else page
    prev_bold_prose = False
    for ln in text_page.extract_text_lines(return_chars=True, strip=True):
        text = re.sub(r"\s+", " ", ln["text"]).strip()
        chars = [c for c in ln["chars"] if c["text"].strip()]
        if not text or not chars:
            continue
        if len(_CID.findall(text)) >= 3:
            # The font has no usable character map: the text is glyph codes, not words.
            stats.unreadable_lines += 1
            continue
        bold = all(_BOLD.search(c.get("fontname", "")) for c in chars)
        big = body > 0 and min(c["size"] for c in chars) >= body + 1.0
        headingish = (
            (bold or big)
            and len(text) <= _HEADING_MAX_CHARS
            and any(ch.isalpha() for ch in text)
            and not text[0].islower()
            and not _RUNS_ON.search(text)
            and not prev_bold_prose
        )
        # A bold line too long to be a heading is bold prose; its next line, also bold,
        # is the rest of that sentence and not a heading either.
        prev_bold_prose = bold and not headingish
        if headingish:
            stats.heading_lines += 1
            text = ("# " if big else "## ") + text
        items.append((ln["top"], text))
    items.sort(key=lambda it: it[0])
    return items


def _strip_boilerplate(pages: list[list[str]], stats: ExtractStats) -> list[list[str]]:
    """Drop running headers and footers, bare page numbers and blank-page notices."""
    top_n, bottom_n = _EDGE_LINES

    def keys(line: str) -> set[str]:
        # A marked heading is compared exactly: "Section 2" at the top of page 2 is not
        # the same line as "Section 3" at the top of page 3. Other lines are compared
        # with numbers blanked, so "Page 2 of 9" and "Page 3 of 9" match.
        if line.startswith("#"):
            return {"=" + _norm(line, True)}
        return {"=" + _norm(line, True), "#" + _norm(line, False)}

    seen: Counter[str] = Counter()
    for lines in pages:
        seen.update(set().union(*(keys(x) for x in lines[:top_n] + lines[-bottom_n:])))
    threshold = max(3, int(0.4 * len(pages)))
    repeated = {k for k, n in seen.items() if n >= threshold}

    out = []
    for lines in pages:
        keep = []
        last = len(lines) - 1
        for i, line in enumerate(lines):
            at_edge = i < top_n or i > last - bottom_n
            boiler = at_edge and (
                bool(keys(line) & repeated) or bool(_PAGE_NUMBER.match(_norm(line, False)))
            )
            if boiler or _BLANK_PAGE.match(line):
                stats.boilerplate_lines_removed += 1
                continue
            keep.append(line)
        out.append(keep)
    return out


def extract_pdf(path: Path, document: str) -> Extracted:
    stats = ExtractStats()
    raw: list[list[str]] = []
    with pdfplumber.open(path) as pdf:
        body = _body_size(pdf)
        for page in pdf.pages:
            items = _page_items(page, body, stats)
            raw.append([line for _, text in items for line in text.split("\n")])
            stats.chars += len(page.chars)
    stats.pages = len(raw)
    cleaned = _strip_boilerplate(raw, stats)
    pages = []
    for n, lines in enumerate(cleaned, start=1):
        if not lines:
            stats.empty_pages.append(n)
        pages.append(Page(n, "\n".join(lines)))
    return Extracted(document, pages, stats)
