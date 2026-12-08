# uBixCollie

The retrieval component of the uBix family. uBixCollie indexes documents, finds the passages
that answer a question, and returns them with a citation for each one: document, section and
page.

It is named after Chaser, a Border Collie who learned the names of over 1,000 toys and could
fetch any one of them on request.

> **Status: early, not usable yet.** The first half of indexing works: fetching a collection's
> documents, extracting their text and splitting it into cited chunks. Embeddings, search and
> the MCP tools are not built. Nothing here is ready to install for real use.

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

## Try what exists

Needs Python 3.12 or later.

```
make setup     # .venv with the package and dev tools
make index     # fetch, extract, chunk and report the policy-docs collection
make check     # the gate: format, lint, types, prose style, size budget, tests
```

The documents are downloaded into `data/`, which git ignores: they are never committed.

## Docs

- [How documents are chunked](docs/chunking.md)

## License

BSD 3-Clause, see [LICENSE](LICENSE). The uBix names and logos are covered by
[TRADEMARKS.md](TRADEMARKS.md).
