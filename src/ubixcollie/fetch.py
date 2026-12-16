"""Download a collection's documents and record what was fetched.

Files land in data/<collection>/<id>.pdf. manifest.json lists, per document, the URL,
when it was fetched, its size and its SHA-256, so a later run can tell whether a source
changed.
"""

from __future__ import annotations

import hashlib
import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .sources import Collection

USER_AGENT = "ubixcollie-fetch/0.0 (document indexer)"
MAX_BYTES = 64 * 1024 * 1024
TIMEOUT_S = 60


def _download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        body: bytes = resp.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError(f"{url}: larger than {MAX_BYTES} bytes")
    if not body.startswith(b"%PDF-"):
        raise ValueError(f"{url}: not a PDF (starts with {body[:8]!r})")
    return body


def fetch_collection(coll: Collection, data_dir: Path, *, force: bool = False) -> dict[str, Any]:
    """Fetch every document not already present (or all, with force); write the manifest.

    A failed download is recorded in the manifest with its error and does not stop the
    others.
    """
    out = data_dir / coll.name
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.json"
    old: dict[str, Any] = {}
    if manifest_path.exists():
        old = {d["id"]: d for d in json.loads(manifest_path.read_text())["documents"]}

    entries: list[dict[str, Any]] = []
    for src in coll.documents:
        pdf = out / f"{src.id}.pdf"
        prev = old.get(src.id)
        if not force and pdf.exists() and prev and prev.get("url") == src.url and "sha256" in prev:
            entries.append(prev)
            continue
        entry: dict[str, Any] = {"id": src.id, "title": src.title, "url": src.url}
        try:
            body = _download(src.url)
        except Exception as e:  # recorded, not fatal: one dead link must not stop the rest
            entry["error"] = f"{type(e).__name__}: {e}"
        else:
            pdf.write_bytes(body)
            entry.update(
                fetched_at=datetime.now(UTC).isoformat(timespec="seconds"),
                bytes=len(body),
                sha256=hashlib.sha256(body).hexdigest(),
            )
        entries.append(entry)

    manifest = {"collection": coll.name, "documents": entries}
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest
