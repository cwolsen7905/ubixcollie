"""The MCP server: one search tool per collection.

A tool per collection (``search_policy_docs``, ``search_help_center``) rather than one
tool with a collection argument, so whatever sits in front (an MCP gateway's rules, a
client's settings) can allow each collection to some callers and not others.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .embed import Embedder
from .search import Store, search

MAX_LIMIT = 20
log = logging.getLogger("ubixcollie.serve")


def tool_name(collection: str) -> str:
    return "search_" + collection.replace("-", "_")


def _tool(
    store: Store, embedder: Embedder, collection: str
) -> Callable[[str, int], dict[str, Any]]:
    def run(query: str, limit: int = 5) -> dict[str, Any]:
        try:
            # No caller keys yet: only documents without access keys are searched.
            n = max(1, min(limit, MAX_LIMIT))
            hits = search(store, embedder, collection, query, limit=n, access=())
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


def build_server(store: Store, embedder: Embedder, collections: dict[str, str]) -> MCPServer:
    """collections maps a collection name to the description its tool should carry."""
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
            _tool(store, embedder, name),
            name=tool_name(name),
            title=f"Search {name}",
            description=(
                f"Search {about}. Finds passages by meaning and by exact terms. "
                "Arguments: query (a question or keywords), limit (1 to 20, default 5)."
            ),
            annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
        )
    return server
