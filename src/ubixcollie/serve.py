"""The MCP server: one search tool per collection.

A tool per collection (``search_policy_docs``, ``search_help_center``) rather than one
tool with a collection argument, so whatever sits in front (an MCP gateway's rules, a
client's settings) can allow each collection to some callers and not others.

Which documents a caller may see (their access keys) is decided by whatever authenticated
them, never by the model:

- Over stdio, the keys given at launch (``serve --access``): one process per user.
- Over HTTP, the ``X-Ubixcollie-Access`` header, trusted only from a request that also
  carries ``Authorization: Bearer <UBIXCOLLIE_GATEWAY_TOKEN>``, the secret shared with the
  gateway in front. With the secret set, a call without it is refused. Without it, the
  header is ignored and callers see only documents without keys.

Over HTTP the server also answers plain JSON, for callers that are not MCP clients:
``POST /search`` (same headers, same results as the tools), ``GET /health`` (the process
is up) and ``GET /ready`` (the database answers).
"""

from __future__ import annotations

import hmac
import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from .embed import Embedder
from .search import Mode, Store, search

MAX_LIMIT = 20
log = logging.getLogger("ubixcollie.serve")


def tool_name(collection: str) -> str:
    return "search_" + collection.replace("-", "_")


def caller_access(
    headers: Mapping[str, str] | None, gateway_token: str, launch: Sequence[str]
) -> list[str]:
    """The caller's access keys, from the transport, never from the tool's arguments."""
    if headers is None:  # stdio: the user who started the server
        return list(launch)
    if not gateway_token:  # HTTP with no gateway secret: nothing to trust the header by
        return []
    sent = headers.get("authorization", "")
    expected = f"Bearer {gateway_token}"
    if not hmac.compare_digest(sent.encode(), expected.encode()):
        raise ToolError("Caller not verified: this server takes calls only through its gateway.")
    return [k.strip() for k in headers.get("x-ubixcollie-access", "").split(",") if k.strip()]


class SearchFailedError(Exception):
    """Search could not run; the message is safe to show the caller."""


MODES = ("hybrid", "vector", "keyword")


def _results(
    store: Store,
    embedder: Embedder,
    collection: str,
    query: str,
    limit: int,
    access: list[str],
    mode: Mode = "hybrid",
) -> dict[str, Any]:
    try:
        n = max(1, min(limit, MAX_LIMIT))
        hits = search(store, embedder, collection, query, limit=n, access=access, mode=mode)
    except Exception as e:  # database or embedding model unreachable, or a bug
        # The caller learns that search failed; the details go to the server's log only.
        log.exception("search of %s failed", collection)
        raise SearchFailedError(f"Search failed ({type(e).__name__}). Try again later.") from e
    return {
        "query": query,
        "results": [
            {
                "text": h.text,
                "citation": h.citation(),
                "score": round(h.score, 6),
                "similarity": None if h.similarity is None else round(h.similarity, 4),
                "matched": sorted(h.ranks),
            }
            for h in hits
        ],
        "note": "" if hits else "No passage matched. Say so rather than answer.",
    }


def _tool(
    store: Store,
    embedder: Embedder,
    collection: str,
    gateway_token: str,
    launch: Sequence[str],
    mode: Mode,
) -> Callable[..., dict[str, Any]]:
    def run(query: str, ctx: Context, limit: int = 5) -> dict[str, Any]:
        access = caller_access(ctx.headers, gateway_token, launch)
        try:
            return _results(store, embedder, collection, query, limit, access, mode)
        except SearchFailedError as e:
            raise ToolError(str(e)) from e

    return run


def _http_routes(
    server: MCPServer,
    store: Store,
    embedder: Embedder,
    names: list[str],
    gateway_token: str,
    ready: Callable[[], object] | None,
    default_mode: Mode,
) -> None:
    async def health(request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "collections": names})

    async def readiness(request: Request) -> JSONResponse:
        try:
            if ready is not None:
                await run_in_threadpool(ready)
        except Exception as e:
            log.warning("not ready: %s", e)  # the details stay in the log: /ready needs no secret
            return JSONResponse({"status": "unavailable"}, 503)
        return JSONResponse({"status": "ready", "collections": names})

    async def search_json(request: Request) -> JSONResponse:
        try:
            access = caller_access(request.headers, gateway_token, ())
        except ToolError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or not isinstance(body.get("query"), str):
            return JSONResponse({"error": "send JSON with collection and query"}, 400)
        collection, limit = body.get("collection"), body.get("limit", 5)
        if collection not in names:
            return JSONResponse({"error": f"no collection {collection!r} here"}, 404)
        if not isinstance(limit, int) or isinstance(limit, bool):
            return JSONResponse({"error": "limit must be a whole number"}, 400)
        mode = body.get("mode", default_mode)
        if mode not in MODES:
            return JSONResponse({"error": f"mode must be one of {', '.join(MODES)}"}, 400)
        try:
            out = await run_in_threadpool(
                _results, store, embedder, collection, body["query"], limit, access, mode
            )
        except SearchFailedError as e:
            return JSONResponse({"error": str(e)}, 503)
        return JSONResponse(out)

    # The SDK's custom routes take Starlette requests: Starlette comes with mcp for this.
    route: Any = server.custom_route  # the SDK's decorator is untyped
    route("/health", methods=["GET"])(health)
    route("/ready", methods=["GET"])(readiness)
    route("/search", methods=["POST"])(search_json)


def build_server(
    store: Store,
    embedder: Embedder,
    collections: dict[str, str],
    *,
    gateway_token: str = "",
    access: Sequence[str] = (),
    ready: Callable[[], object] | None = None,
    mode: Mode = "hybrid",
) -> MCPServer:
    """collections maps a collection name to the description its tool should carry.

    gateway_token is the secret an HTTP gateway sends; access is the stdio caller's keys;
    ready raises when the server cannot serve (the database is down), for ``/ready``;
    mode is how the tools search, and the default for ``POST /search``.
    """
    server = MCPServer(
        "ubixcollie",
        instructions=(
            "Search tools over document collections. Each result is a passage with its"
            " citation (document, section, pages, source). Answer only from the passages"
            " returned and cite each one you use; if none answers the question, say so."
        ),
    )
    for name, description in collections.items():
        about = description or f"the {name} collection"
        server.add_tool(
            _tool(store, embedder, name, gateway_token, access, mode),
            name=tool_name(name),
            title=f"Search {name}",
            description=(
                f"Search {about}. Finds passages by meaning and by exact terms. "
                "Arguments: query (a question or keywords), limit (1 to 20, default 5)."
            ),
            annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
        )
    _http_routes(server, store, embedder, list(collections), gateway_token, ready, mode)
    return server
