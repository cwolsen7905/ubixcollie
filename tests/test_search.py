"""Embedding providers, rank fusion, search, evals and the MCP server, with fakes."""

from __future__ import annotations

import asyncio
import json
import math
import urllib.request
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from ubixcollie import embed, evals
from ubixcollie.embed import HashEmbedder, HTTPEmbedder
from ubixcollie.search import Hit, fuse, search
from ubixcollie.serve import build_server, caller_access, tool_name


def hit(doc: str, idx: int, text: str = "", section: str = "S") -> Hit:
    return Hit(doc, idx, doc.title(), f"https://example.test/{doc}", section, 1, 1, text)


class FakeStore:
    """Vector search by cosine over hash vectors, keyword search by word overlap."""

    def __init__(self, hits: list[Hit]) -> None:
        self.hits = hits
        self.vectors = HashEmbedder().embed([h.section + " " + h.text for h in hits])
        self.calls: list[str] = []

    def vector_search(
        self,
        collection: str,
        model: str,
        vector: list[float],
        limit: int,
        access: Sequence[str] | None = (),
    ) -> list[Hit]:
        self.calls.append("vector")
        scored = [
            (sum(a * b for a, b in zip(v, vector, strict=True)), h)
            for v, h in zip(self.vectors, self.hits, strict=True)
        ]
        ranked = sorted(scored, key=lambda s: -s[0])[:limit]
        return [replace(h, similarity=sim) for sim, h in ranked]

    def keyword_search(
        self, collection: str, query: str, limit: int, access: Sequence[str] | None = ()
    ) -> list[Hit]:
        self.calls.append("keyword")
        words = set(query.lower().split())
        scored = [(len(words & set(h.text.lower().split())), h) for h in self.hits]
        return [h for n, h in sorted(scored, key=lambda s: -s[0]) if n][:limit]


HITS = [
    hit("bonds", 0, "at least 80% of bonds are rated BBB- or better", "Credit Quality"),
    hit("bonds", 1, "duration stays within one year of the benchmark", "Duration"),
    hit("cash", 0, "cash is held at the custodian bank overnight", "Cash"),
    hit("equity", 0, "equity managers vote proxies for the plan", "Proxy Voting"),
]


# Embeddings


def test_hash_embedder_is_deterministic_and_normalised() -> None:
    e = HashEmbedder(64)
    a, b, c = e.embed(["BBB- bonds", "BBB- bonds", "proxy voting"])
    assert a == b
    assert math.isclose(sum(x * x for x in a), 1.0)
    assert a != c
    assert e.model == "hash-64"


def test_http_embedder_posts_batches_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []

    class Resp:
        def __init__(self, body: bytes) -> None:
            self.body = body

        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def read(self) -> bytes:
            return self.body

    def fake(req: urllib.request.Request, timeout: float) -> Resp:
        assert req.full_url == "http://models.test/v1/embeddings"
        assert req.get_header("Authorization") == "Bearer k"
        payload = json.loads(req.data)  # type: ignore[arg-type]
        seen.append(payload)
        data = [{"index": i, "embedding": [len(t), i]} for i, t in enumerate(payload["input"])]
        return Resp(json.dumps({"data": list(reversed(data))}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    e = HTTPEmbedder("http://models.test/v1/", "m", api_key="k", query_prefix="q: ", batch=2)
    assert e.embed(["a", "bb", "ccc"]) == [[1.0, 0.0], [2.0, 1.0], [3.0, 0.0]]
    assert [p["input"] for p in seen] == [["a", "bb"], ["ccc"]]
    assert e.embed(["x"], query=True) == [[4.0, 0.0]]
    assert seen[-1] == {"model": "m", "input": ["q: x"]}


def test_provider_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("URL", "MODEL", "API_KEY", "QUERY_PREFIX", "DOCUMENT_PREFIX"):
        monkeypatch.delenv(f"UBIXCOLLIE_EMBED_{var}", raising=False)
    assert isinstance(embed.from_env(), HashEmbedder)
    monkeypatch.setenv("UBIXCOLLIE_EMBED_URL", "http://models.test/v1")
    with pytest.raises(ValueError, match="MODEL"):
        embed.from_env()
    monkeypatch.setenv("UBIXCOLLIE_EMBED_MODEL", "nomic-embed-text")
    e = embed.from_env()
    assert isinstance(e, HTTPEmbedder)
    assert e.model == "nomic-embed-text"


# Fusion and search


def test_fusion_rewards_agreement() -> None:
    a, b, c = hit("a", 0), hit("b", 0), hit("c", 0)
    fused = fuse({"vector": [a, b], "keyword": [c, b]}, weights={})
    assert fused[0].document == "b"
    assert fused[0].ranks == {"vector": 2, "keyword": 2}
    assert math.isclose(fused[0].score, 2 / 62)
    # A list given half weight counts half.
    weighted = fuse({"vector": [a], "keyword": [c]}, weights={"keyword": 0.5})
    assert [h.document for h in weighted] == ["a", "c"]
    assert math.isclose(weighted[1].score, 0.5 / 61)
    assert {h.document for h in fused} == {"a", "b", "c"}


def test_search_modes() -> None:
    store = FakeStore(HITS)
    e = HashEmbedder()
    top = search(store, e, "c", "bonds rated BBB-", limit=2)
    assert top[0].text.startswith("at least 80%")
    assert store.calls == ["vector", "keyword"]
    store.calls.clear()
    search(store, e, "c", "cash", mode="keyword")
    assert store.calls == ["keyword"]
    assert search(store, e, "c", "   ") == []


def test_citation() -> None:
    h = Hit("d", 3, "Doc", "https://example.test/d", "A > B", 4, 5, "text")
    assert h.citation() == {
        "document": "d",
        "title": "Doc",
        "section": "A > B",
        "pages": "4-5",
        "source": "https://example.test/d",
    }


# Evals


def test_eval_scores(tmp_path: Path) -> None:
    path = tmp_path / "c.jsonl"
    path.write_text(
        '{"id": "q1", "question": "bonds rated BBB-", "document": "bonds", '
        '"section": "credit", "value": "80%"}\n'
        "// a comment line\n"
        '{"id": "q2", "question": "proxies", "document": "equity"}\n'
        '{"question": "derivatives", "document": "missing"}\n'
    )
    qs = evals.load_questions(path)
    assert [q.id for q in qs] == ["q1", "q2", "line-4"]
    results = evals.score(FakeStore(HITS), HashEmbedder(), "c", qs, k=3, modes=("keyword",))
    r = results["keyword"]
    assert r["ranks"] == {"q1": 1, "q2": 1, "line-4": 0}
    assert math.isclose(r["hit@3"], 2 / 3)
    assert r["value@3"] == 1.0
    assert "| keyword | 0.67 | 0.67 | 0.67 | 1.00 |" in evals.render(results, 3)


def test_eval_file_errors(tmp_path: Path) -> None:
    path = tmp_path / "c.jsonl"
    path.write_text('{"id": "q", "question": "x", "document": "d", "typo": 1}\n')
    with pytest.raises(ValueError, match=r"c\.jsonl:1"):
        evals.load_questions(path)
    path.write_text('{"question": "x", "document": "d"}\nnot json\n')
    with pytest.raises(ValueError, match=r"c\.jsonl:2"):
        evals.load_questions(path)


# MCP server


def test_mcp_server_has_one_read_only_tool_per_collection() -> None:
    server = build_server(
        FakeStore(HITS), HashEmbedder(), {"policy-docs": "pension policies", "help": ""}
    )

    async def run() -> None:
        async with Client(server) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert set(tools) == {"search_policy_docs", "search_help"}
            tool = tools["search_policy_docs"]
            assert "pension policies" in (tool.description or "")
            assert tool.annotations is not None and tool.annotations.read_only_hint

            result = await client.call_tool(
                "search_policy_docs", {"query": "BBB- bonds", "limit": 1}
            )
            assert not result.is_error
            data = result.structured_content
            assert data is not None
            (first,) = data["results"]
            assert "BBB-" in first["text"]
            assert first["citation"]["section"] == "Credit Quality"
            assert first["citation"]["source"] == "https://example.test/bonds"

            empty = await client.call_tool("search_help", {"query": "   "})
            assert empty.structured_content is not None
            assert empty.structured_content["results"] == []
            assert "No passage" in empty.structured_content["note"]

    asyncio.run(run())


def test_tool_names() -> None:
    assert tool_name("policy-docs") == "search_policy_docs"


class BrokenStore(FakeStore):
    def keyword_search(
        self, collection: str, query: str, limit: int, access: Sequence[str] | None = ()
    ) -> list[Hit]:
        raise ConnectionError("db at 10.0.0.5 refused")


def test_mcp_tool_error_hides_details() -> None:
    server = build_server(BrokenStore(HITS), HashEmbedder(), {"help": ""})

    async def run() -> None:
        async with Client(server) as client:
            result = await client.call_tool("search_help", {"query": "refund"})
            assert result.is_error
            text = str(result.content[0])
            assert "Search failed (ConnectionError)" in text
            assert "10.0.0.5" not in text

    asyncio.run(run())


def test_a_bare_string_is_not_taken_as_access_keys() -> None:
    with pytest.raises(TypeError, match="not the string 'hr'"):
        search(FakeStore(HITS), HashEmbedder(), "c", "q", access="hr")


# Who the caller is: from the transport, never from the tool's arguments


def test_caller_access_comes_from_the_transport() -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    assert caller_access(None, "", ["hr"]) == ["hr"]  # stdio: the keys given at launch
    keys = {"x-ubixcollie-access": "hr, legal,"}
    assert caller_access(keys, "", ["hr"]) == []  # HTTP, no gateway secret: header ignored
    ok = {"authorization": "Bearer s3cret", **keys}
    assert caller_access(ok, "s3cret", []) == ["hr", "legal"]
    for bad in ({**keys}, {"authorization": "Bearer guess", **keys}):
        with pytest.raises(ToolError, match="only through its gateway"):
            caller_access(bad, "s3cret", [])


def test_the_model_cannot_set_access_keys() -> None:
    server = build_server(FakeStore(HITS), HashEmbedder(), {"help": ""})

    async def run() -> None:
        async with Client(server) as client:
            (tool,) = (await client.list_tools()).tools
            assert set(tool.input_schema["properties"]) == {"query", "limit"}

    asyncio.run(run())


def _get(server: object, path: str) -> tuple[int, dict[str, object]]:
    """Call one of the server's plain HTTP routes in process."""
    import json

    from starlette.requests import Request

    routes = server._custom_starlette_routes  # type: ignore[attr-defined]
    (route,) = [r for r in routes if r.path == path]
    request = Request({"type": "http", "method": "GET", "path": path, "headers": []})
    response = asyncio.run(route.endpoint(request))
    return response.status_code, json.loads(response.body)


def test_ready_answers_only_when_the_database_does() -> None:
    def down() -> None:
        raise ConnectionError("database unreachable")

    up = build_server(FakeStore(HITS), HashEmbedder(), {"help": ""}, ready=lambda: (1, 2))
    assert _get(up, "/ready") == (200, {"status": "ready", "collections": ["help"]})
    broken = build_server(FakeStore(HITS), HashEmbedder(), {"help": ""}, ready=down)
    assert _get(broken, "/ready") == (503, {"status": "unavailable"})
    assert _get(broken, "/health")[0] == 200  # alive, just not ready


def test_fusion_keeps_the_similarity_from_search_by_meaning() -> None:
    a = replace(hit("a", 0), similarity=0.81)
    b = hit("b", 0)  # found by keywords only
    fused = fuse({"vector": [a], "keyword": [b, hit("a", 0)]})
    assert [(h.document, h.similarity, sorted(h.ranks)) for h in fused] == [
        ("a", 0.81, ["keyword", "vector"]),
        ("b", None, ["keyword"]),
    ]


def test_results_say_how_each_passage_was_found_and_the_server_mode_applies() -> None:
    store = FakeStore(HITS)
    server = build_server(store, HashEmbedder(), {"help": ""}, mode="vector")

    async def run() -> dict[str, Any]:
        async with Client(server) as client:
            r = await client.call_tool("search_help", {"query": "BBB- bonds"})
            out: dict[str, Any] = r.structured_content or {}
            return out

    out = asyncio.run(run())
    assert store.calls == ["vector"]  # the server's mode, not the default hybrid
    assert out["results"] and all(r["matched"] == ["vector"] for r in out["results"])
    assert all(isinstance(r["similarity"], float) for r in out["results"])
