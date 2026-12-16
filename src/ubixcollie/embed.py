"""Embedding providers: text to vectors, behind one small interface.

- ``HTTPEmbedder`` calls any OpenAI-compatible ``POST {url}/embeddings`` endpoint: a
  local model server (Ollama, llama.cpp, vLLM and others) or a hosted API.
- ``HashEmbedder`` needs no model: words hashed into a fixed-size vector. It measures word
  overlap, not meaning, and exists for tests, CI and trying the pipeline offline.

Changing the model means indexing again: the model name is stored with every chunk.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.request
from collections.abc import Sequence
from typing import Protocol


class Embedder(Protocol):
    model: str

    def embed(self, texts: Sequence[str], *, query: bool = False) -> list[list[float]]:
        """One vector per text. query=True for a search question, False for a passage."""
        ...


class HTTPEmbedder:
    def __init__(
        self,
        url: str,
        model: str,
        *,
        api_key: str = "",
        query_prefix: str = "",
        document_prefix: str = "",
        batch: int = 32,
        timeout: float = 120,
    ) -> None:
        self.url = url.rstrip("/") + "/embeddings"
        self.model = model
        self.api_key = api_key
        self.prefixes = (document_prefix, query_prefix)
        self.batch = batch
        self.timeout = timeout

    def _post(self, texts: list[str]) -> list[list[float]]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = json.dumps({"model": self.model, "input": texts}).encode()
        req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read())
        items = sorted(data["data"], key=lambda d: d["index"])
        if len(items) != len(texts):
            raise ValueError(f"{self.url}: asked for {len(texts)} vectors, got {len(items)}")
        return [[float(x) for x in d["embedding"]] for d in items]

    def embed(self, texts: Sequence[str], *, query: bool = False) -> list[list[float]]:
        prefix = self.prefixes[query]
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            out += self._post([prefix + t for t in texts[i : i + self.batch]])
        if out and len({len(v) for v in out}) != 1:
            raise ValueError(f"{self.url}: vectors of different lengths")
        return out


class HashEmbedder:
    """Word-overlap vectors: deterministic, offline, and not a model of meaning."""

    def __init__(self, dims: int = 256) -> None:
        self.dims = dims
        self.model = f"hash-{dims}"

    def embed(self, texts: Sequence[str], *, query: bool = False) -> list[list[float]]:
        out = []
        for text in texts:
            v = [0.0] * self.dims
            for word in re.findall(r"[a-z0-9][a-z0-9%+\-]*", text.lower()):
                h = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=8).digest())
                v[h % self.dims] += 1.0 if (h >> 32) & 1 else -1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out


def from_env() -> Embedder:
    """The provider set by UBIXCOLLIE_EMBED_* variables; the hash provider if none is."""
    url = os.environ.get("UBIXCOLLIE_EMBED_URL", "")
    if not url:
        return HashEmbedder()
    model = os.environ.get("UBIXCOLLIE_EMBED_MODEL", "")
    if not model:
        raise ValueError("UBIXCOLLIE_EMBED_URL is set but UBIXCOLLIE_EMBED_MODEL is not")
    return HTTPEmbedder(
        url,
        model,
        api_key=os.environ.get("UBIXCOLLIE_EMBED_API_KEY", ""),
        query_prefix=os.environ.get("UBIXCOLLIE_EMBED_QUERY_PREFIX", ""),
        document_prefix=os.environ.get("UBIXCOLLIE_EMBED_DOCUMENT_PREFIX", ""),
    )
