"""Types shared by extraction, chunking and reporting."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

TABLE_OPEN = "[table]"
TABLE_CLOSE = "[/table]"


@dataclass(frozen=True)
class Page:
    """One page of a document's text, numbered from 1 as the PDF viewer shows it."""

    number: int
    text: str


@dataclass
class Chunk:
    """A passage ready to index, with what a citation needs."""

    document: str
    index: int
    section: str
    """Heading path where the chunk starts, outermost first, joined by " > "."""
    page_start: int
    page_end: int
    text: str
    kind: str = "text"
    """"text", or "contents" for a table of contents."""
    headings: list[str] = field(default_factory=list)
    """Every heading that starts inside the chunk."""
    tables: int = 0
    overlap_chars: int = 0
    """Length of the leading text repeated from the previous chunk of the same section."""
    oversize: bool = False
    """True when one clause or table alone is longer than the size limit and was kept whole."""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
