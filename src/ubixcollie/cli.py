"""Command line: ubixcollie {fetch,extract,chunk,report,all} COLLECTION."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import report
from .chunk import ChunkConfig, chunk_document
from .extract import extract_pdf
from .fetch import fetch_collection
from .model import Chunk, Page
from .sources import load_collection


def _fetch(args: argparse.Namespace) -> int:
    coll = load_collection(args.collections / f"{args.collection}.toml")
    manifest = fetch_collection(coll, args.data, force=args.force)
    failed = 0
    for d in manifest["documents"]:
        if "error" in d:
            failed += 1
            print(f"FAILED {d['id']}: {d['error']}", file=sys.stderr)
        else:
            print(f"ok     {d['id']} ({d['bytes']} bytes, sha256 {d['sha256'][:12]})")
    return 1 if failed == len(manifest["documents"]) else 0


def _fetched_ids(base: Path) -> list[str]:
    manifest = json.loads((base / "manifest.json").read_text())
    return [d["id"] for d in manifest["documents"] if "sha256" in d]


def _extract(args: argparse.Namespace) -> int:
    base = args.data / args.collection
    out = base / "pages"
    out.mkdir(exist_ok=True)
    for doc in _fetched_ids(base):
        ex = extract_pdf(base / f"{doc}.pdf", doc)
        payload = {
            "document": doc,
            "stats": asdict(ex.stats),
            "pages": [asdict(p) for p in ex.pages],
        }
        (out / f"{doc}.json").write_text(json.dumps(payload, indent=1) + "\n")
        s = ex.stats
        print(f"{doc}: {s.pages} pages, {s.tables_kept} tables, {s.heading_lines} heading lines")
    return 0


def _config(args: argparse.Namespace) -> ChunkConfig:
    return ChunkConfig(
        max_chars=args.max_chars, min_chars=args.min_chars, overlap_chars=args.overlap
    )


def _chunk(args: argparse.Namespace) -> int:
    base = args.data / args.collection
    out = base / "chunks"
    out.mkdir(exist_ok=True)
    cfg = _config(args)
    for doc in _fetched_ids(base):
        payload = json.loads((base / "pages" / f"{doc}.json").read_text())
        pages = [Page(p["number"], p["text"]) for p in payload["pages"]]
        chunks = chunk_document(doc, pages, cfg)
        with (out / f"{doc}.jsonl").open("w") as f:
            for c in chunks:
                f.write(json.dumps(c.to_dict()) + "\n")
        print(f"{doc}: {len(chunks)} chunks")
    return 0


def _report(args: argparse.Namespace) -> int:
    base = args.data / args.collection
    manifest = json.loads((base / "manifest.json").read_text())
    stats, chunks = {}, {}
    for doc in _fetched_ids(base):
        stats[doc] = json.loads((base / "pages" / f"{doc}.json").read_text())["stats"]
        with (base / "chunks" / f"{doc}.jsonl").open() as f:
            chunks[doc] = [Chunk(**json.loads(line)) for line in f]
    text = report.render(args.collection, manifest, stats, chunks, args.max_chars)
    (base / "report.md").write_text(text)
    print(f"wrote {base / 'report.md'}")
    return 0


def _all(args: argparse.Namespace) -> int:
    for step in (_fetch, _extract, _chunk, _report):
        rc = step(args)
        if rc:
            return rc
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ubixcollie")
    parser.add_argument("--data", type=Path, default=Path("data"), help="data folder")
    parser.add_argument("--collections", type=Path, default=Path("collections"))
    sub = parser.add_subparsers(dest="cmd", required=True)
    steps = {
        "fetch": (_fetch, "download a collection's documents and write manifest.json"),
        "extract": (_extract, "PDF to page text (pages/<id>.json)"),
        "chunk": (_chunk, "page text to chunks (chunks/<id>.jsonl)"),
        "report": (_report, "write report.md on extraction and chunking"),
        "all": (_all, "fetch, extract, chunk and report"),
    }
    defaults = ChunkConfig()
    for name, (fn, help_text) in steps.items():
        p = sub.add_parser(name, help=help_text)
        p.add_argument("collection")
        p.set_defaults(fn=fn)
        if name in ("fetch", "all"):
            p.add_argument("--force", action="store_true", help="download again")
        if name in ("chunk", "report", "all"):
            p.add_argument("--max-chars", type=int, default=defaults.max_chars)
            p.add_argument("--min-chars", type=int, default=defaults.min_chars)
            p.add_argument("--overlap", type=int, default=defaults.overlap_chars)
    args = parser.parse_args(argv)
    rc: int = args.fn(args)
    return rc


if __name__ == "__main__":
    sys.exit(main())
