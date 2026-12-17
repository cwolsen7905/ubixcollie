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
"""

from __future__ import annotations

import hmac
import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .embed import Embedder
from .search import Store, search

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


def _tool(
    store: Store, embedder: Embedder, collection: str, gateway_token: str, launch: Sequence[str]
) -> Callable[..., dict[str, Any]]:
    def run(query: str, ctx: Context, limit: int = 5) -> dict[str, Any]:
        access = caller_access(ctx.headers, gateway_token, launch)
        try:
            n = max(1, min(limit, MAX_LIMIT))
            hits = search(store, embedder, collection, query, limit=n, access=access)
        except Exception as e:  # database or embedding model unreachable, or a bug
            # The caller learns that search failed; the details go to the server's log only.
            log.exception("search_%s failed", collection)
            raise ToolError(f"Search failed ({type(e).__name__}). Try again later.") from e
        return {
            "query": query,
            "results": [{"text": h.text, "citation": h.citation()} for h in hits],
            "note": "" if hits else "No passage matched. Say so rather than answer.",
        }

    return run


def build_server(
    store: Store,
    embedder: Embedder,
    collections: dict[str, str],
    *,
    gateway_token: str = "",
    access: Sequence[str] = (),
) -> MCPServer:
    """collections maps a collection name to the description its tool should carry.

    gateway_token is the secret an HTTP gateway sends; access is the stdio caller's keys.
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
            _tool(store, embedder, name, gateway_token, access),
            name=tool_name(name),
            title=f"Search {name}",
            description=(
                f"Search {about}. Finds passages by meaning and by exact terms. "
                "Arguments: query (a question or keywords), limit (1 to 20, default 5)."
            ),
            annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
        )
    return server
