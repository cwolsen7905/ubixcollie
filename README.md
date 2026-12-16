# uBixCollie

The retrieval component of the uBix family. uBixCollie indexes documents, finds the passages
that answer a question, and returns them with a citation for each one: document, section and
page.

It is named after Chaser, a Border Collie who learned the names of over 1,000 toys and could
fetch any one of them on request.

> **Status: experimental.** Indexing, hybrid search and the MCP search tool work and are
> tested, on a small public collection. It has not run as a long-lived service, has no
> authentication of its own, and has no answer tool yet. Try it; do not rely on it.

## What it will do

- **Index** PDF and Markdown documents, split at their own structure (headings, numbered
  clauses) so a rule is never cut in half.
- **Search** two ways at once: by meaning (vector search) and by exact terms (full-text search),
  merged into one ranked list. Exact terms matter: a credit rating like "BBB-" or a limit like
  "10%" is easy for meaning-only search to miss.
- **Cite** every result: no passage, no answer.
- **Serve** each collection as an MCP tool, designed to sit behind
  [uBixGate](https://gitlab.brainchurts.com/ubixsys/ubixgate), which decides who may search
  what and audits every call.
- **Measure** retrieval quality with an eval set that runs in CI.

## Built on

PostgreSQL with pgvector, Python, the Model Context Protocol.

## Try it

Needs Python 3.12 or later. Search needs PostgreSQL with pgvector and, for search by
meaning, an OpenAI-compatible embedding endpoint (a local model server works).

```
make setup                                  # .venv with the package and dev tools
make index                                  # fetch, extract, chunk, report policy-docs
export UBIXCOLLIE_DSN="host=localhost dbname=collie user=collie"
export UBIXCOLLIE_EMBED_URL=http://localhost:11434/v1 UBIXCOLLIE_EMBED_MODEL=nomic-embed-text
.venv/bin/ubixcollie index policy-docs
.venv/bin/ubixcollie search policy-docs "What is the minimum allocation to fixed income?"
.venv/bin/ubixcollie serve policy-docs      # MCP server over stdio
make check                                  # the gate
```

Fetched documents go into `data/`, which git ignores: they are never committed.

## Docs

- [How documents are chunked](docs/chunking.md)
- [Indexing, search, the MCP server and evals](docs/search.md)

## License

BSD 3-Clause, see [LICENSE](LICENSE). The uBix names and logos are covered by
[TRADEMARKS.md](TRADEMARKS.md).
