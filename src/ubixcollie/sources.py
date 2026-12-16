"""Collections: which documents belong to one, and where they come from."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    url: str


@dataclass(frozen=True)
class Collection:
    name: str
    documents: tuple[Source, ...]


def load_collection(path: Path) -> Collection:
    """Read a collection file (collections/<name>.toml) and check it."""
    with path.open("rb") as f:
        raw = tomllib.load(f)
    name = raw.get("name")
    if not isinstance(name, str) or not _ID.match(name):
        raise ValueError(f"{path}: 'name' must be a lowercase id")
    docs: list[Source] = []
    seen: set[str] = set()
    for i, d in enumerate(raw.get("document", [])):
        if not isinstance(d, dict):
            raise ValueError(f"{path}: document {i} is not a table")
        doc_id, title, url = d.get("id"), d.get("title"), d.get("url")
        if not isinstance(doc_id, str) or not _ID.match(doc_id):
            raise ValueError(f"{path}: document {i}: 'id' must be a lowercase id")
        if doc_id in seen:
            raise ValueError(f"{path}: duplicate document id {doc_id!r}")
        if not isinstance(title, str) or not title:
            raise ValueError(f"{path}: document {doc_id}: 'title' is required")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError(f"{path}: document {doc_id}: 'url' must be https")
        seen.add(doc_id)
        docs.append(Source(doc_id, title, url))
    if not docs:
        raise ValueError(f"{path}: no documents")
    return Collection(name, tuple(docs))
