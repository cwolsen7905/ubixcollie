"""Collections: which documents belong to one, and where they come from.

A collection file (``<name>.toml``) lists documents. Each one has an ``id`` and a
``title`` and comes from either a ``url`` (downloaded by ``fetch``) or a ``path`` (a
local file, relative to the collection file). A ``[[folder]]`` entry adds every PDF,
Markdown and HTML file under a local folder. A local document may also give a ``url``:
it is only used in citations, for example the public page the file was exported from.

A ``[[manifest]]`` entry names a JSON Lines file that something else writes: a sync from
a document system, say. Each line is one document, ``{"id", "title", "path"}`` with an
optional ``url`` and ``access``, and paths are relative to the manifest. uBixCollie does
not fetch from document systems itself; it indexes what a sync puts in a manifest.

A document, folder or manifest line may list ``access`` keys. A search returns a document with keys
only to a caller holding at least one of them; a document without keys is open to every
caller of the collection. ``access = "required"`` at the top of the file refuses any
document without keys, for collections that must fail closed.

Collection files for private documents belong outside this repository: point
``--collections`` (or ``UBIXCOLLIE_COLLECTIONS``) at the folder that holds them.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# Document ids may keep the case and underscores of ids from elsewhere (a Google Doc id).
_DOC_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_KEY = re.compile(r"^[a-z0-9][a-z0-9._:-]*$")  # an access key: hr, team:finance
SUFFIXES = {
    ".pdf": "pdf",
    ".md": "md",
    ".markdown": "md",
    ".txt": "md",
    ".html": "html",
    ".htm": "html",
}


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    url: str = ""
    path: Path | None = None
    access: tuple[str, ...] = ()

    @property
    def citation(self) -> str:
        """Where a reader can find the document: its URL, else its file name."""
        return self.url or (f"file:{self.path.name}" if self.path else "")


@dataclass(frozen=True)
class Collection:
    name: str
    documents: tuple[Source, ...]
    description: str = ""
    access_required: bool = False


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _access(path: Path, where: str, raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(k, str) and _KEY.match(k) for k in raw):
        raise ValueError(f"{path}: {where}: 'access' must be a list of lowercase keys")
    return tuple(sorted(set(raw)))


def _document(path: Path, i: int, d: Any) -> Source:
    if not isinstance(d, dict):
        raise ValueError(f"{path}: document {i} is not a table")
    doc_id, title, url, local = d.get("id"), d.get("title"), d.get("url", ""), d.get("path")
    if not isinstance(doc_id, str) or not _DOC_ID.match(doc_id):
        raise ValueError(f"{path}: document {i}: 'id' must be letters, digits, '_' and '-'")
    if not isinstance(title, str) or not title:
        raise ValueError(f"{path}: document {doc_id}: 'title' is required")
    if url and (not isinstance(url, str) or not url.startswith("https://")):
        raise ValueError(f"{path}: document {doc_id}: 'url' must be https")
    if local is None and not url:
        raise ValueError(f"{path}: document {doc_id}: give a 'url' or a 'path'")
    file = (path.parent / str(local)).resolve() if local is not None else None
    if file is not None and file.suffix.lower() not in SUFFIXES:
        raise ValueError(f"{path}: document {doc_id}: unsupported file type {file.suffix!r}")
    return Source(doc_id, title, url, file, _access(path, f"document {doc_id}", d.get("access")))


def _folder(path: Path, i: int, f: Any) -> list[Source]:
    if not isinstance(f, dict) or not isinstance(f.get("path"), str):
        raise ValueError(f"{path}: folder {i} needs a 'path'")
    root = (path.parent / f["path"]).resolve()
    if not root.is_dir():
        raise ValueError(f"{path}: folder {root} does not exist")
    prefix = f.get("id_prefix", "")
    access = _access(path, f"folder {i}", f.get("access"))
    out = []
    for file in sorted(root.rglob("*")):
        if file.is_file() and file.suffix.lower() in SUFFIXES:
            rel = file.relative_to(root).with_suffix("")
            title = file.stem.replace("-", " ").replace("_", " ").strip().capitalize()
            doc_id = _slug(f"{prefix}-{rel}" if prefix else str(rel))
            out.append(Source(doc_id, title, "", file, access))
    return out


def _manifest(path: Path, i: int, m: Any) -> list[Source]:
    if not isinstance(m, dict) or not isinstance(m.get("path"), str):
        raise ValueError(f"{path}: manifest {i} needs a 'path'")
    file = (path.parent / m["path"]).resolve()
    if not file.is_file():
        raise ValueError(f"{path}: manifest {file} does not exist")
    out = []
    for n, line in enumerate(file.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError as e:
            raise ValueError(f"{file}:{n}: not JSON ({e.msg})") from None
        if isinstance(entry, dict) and entry.get("path") is None:
            raise ValueError(f"{file}:{n}: a manifest line needs a 'path'")
        doc = _document(file, n, entry)
        if doc.path is not None and not doc.path.is_relative_to(file.parent):
            # A sync writes its manifest beside its export: it may not reach outside it.
            raise ValueError(f"{file}:{n}: 'path' must be inside the manifest's folder")
        out.append(doc)
    return out


def load_collection(path: Path) -> Collection:
    """Read a collection file and check it."""
    with path.open("rb") as f:
        raw = tomllib.load(f)
    name = raw.get("name")
    if not isinstance(name, str) or not _ID.match(name):
        raise ValueError(f"{path}: 'name' must be a lowercase id")
    docs = [_document(path, i, d) for i, d in enumerate(raw.get("document", []))]
    for i, f in enumerate(raw.get("folder", [])):
        docs.extend(_folder(path, i, f))
    for i, m in enumerate(raw.get("manifest", [])):
        docs.extend(_manifest(path, i, m))
    seen: set[str] = set()
    for d in docs:  # case-blind: ids name files, and some file systems ignore case
        if d.id.lower() in seen:
            raise ValueError(f"{path}: duplicate document id {d.id!r} (ids ignore case)")
        seen.add(d.id.lower())
    if not docs:
        raise ValueError(f"{path}: no documents")
    description = raw.get("description", "")
    if not isinstance(description, str):
        raise ValueError(f"{path}: 'description' must be text")
    if raw.get("access", "open") not in ("open", "required"):
        raise ValueError(f'{path}: \'access\' must be "open" or "required"')
    required = raw.get("access") == "required"
    open_docs = [d.id for d in docs if not d.access]
    if required and open_docs:
        raise ValueError(f"{path}: access is required but these have no keys: {open_docs[:5]}")
    return Collection(name, tuple(docs), description.strip(), required)
