# Indexing, search and the MCP server

> **Status: experimental.** Search works end to end, and the PostgreSQL code is tested in
> CI against a real pgvector database. It has not run as a long-lived service yet, has
> no authentication of its own, and has been measured on one small collection only.

## What you need

| Need | Why | Notes |
|---|---|---|
| Python 3.12 or later | uBixCollie itself | `make setup` creates `.venv` |
| PostgreSQL with pgvector | Stores chunks, vectors and the full-text index | Its own database and login. An administrator runs `CREATE EXTENSION vector` once if the login may not |
| An embedding endpoint | Turns text into vectors for search by meaning | Any OpenAI-compatible `/v1/embeddings`: a local model server (Ollama, llama.cpp, vLLM) or a hosted API. Without one, a word-overlap stand-in is used, which is only good for trying things out |

## Settings

All settings are environment variables.

| Variable | Meaning |
|---|---|
| `UBIXCOLLIE_DSN` | PostgreSQL connection string, for example `host=db.example dbname=collie user=collie`. Put the password in `PGPASSWORD` or `~/.pgpass`, not here |
| `UBIXCOLLIE_EMBED_URL` | Base URL of the embedding endpoint, for example `http://localhost:11434/v1` |
| `UBIXCOLLIE_EMBED_MODEL` | Embedding model name, for example `nomic-embed-text` |
| `UBIXCOLLIE_EMBED_API_KEY` | Bearer token, if the endpoint needs one |
| `UBIXCOLLIE_EMBED_QUERY_PREFIX`, `UBIXCOLLIE_EMBED_DOCUMENT_PREFIX` | Text some models expect before questions and passages. nomic-embed-text wants `search_query: ` and `search_document: ` |
| `UBIXCOLLIE_COLLECTIONS` | Folder of collection files (default `collections/`) |
| `UBIXCOLLIE_DATA` | Folder for fetched files and outputs (default `data/`) |
| `UBIXCOLLIE_EVALS` | Folder of eval files (default `evals/`) |

## Index a collection

```
ubixcollie all policy-docs        # fetch, extract, chunk, report, index
```

`index` embeds each document's chunks and stores them. A document is embedded again only
when its content, the chunk settings or the embedding model changed; a document removed
from the collection is removed from the index. Changing the model means every document is
embedded again, because vectors from two models cannot be compared.

## Search

```
ubixcollie search policy-docs "What is the minimum allocation to fixed income?"
ubixcollie search policy-docs "BBB-" --mode keyword
```

Every search runs two ways and merges the results:

- **By meaning:** the question's vector against every chunk's vector (cosine distance,
  exact, no approximate index).
- **By exact terms:** PostgreSQL full-text search over the document title, section path
  and text. Any of the question's words may match, ranked by how densely they cover the
  chunk and divided by its length so long chunks do not win on volume alone.
- **Merged** by weighted reciprocal rank fusion: a chunk scores the sum of
  weight / (60 + its rank) in each list, with the vector list at weight 1 and the keyword
  list at 0.5, so a chunk both methods like rises to the top.

Tables of contents are never returned. Each result carries its citation: document,
title, section path, pages and source URL.

## The MCP server

```
ubixcollie serve policy-docs help-center          # stdio
ubixcollie serve policy-docs --http --port 8000   # Streamable HTTP on 127.0.0.1:8000/mcp
```

The server has one read-only tool per collection, named `search_<collection>` with
dashes as underscores (`search_policy_docs`). It takes `query` and `limit` (1 to 20). It
returns the passages with their citations and tells the model to answer only from them.
If nothing matches, the result says so. If the database or the embedding endpoint cannot
be reached, the tool returns an error naming only the kind of failure; details go to the
server's log.

A client that launches servers over stdio can be configured like this:

```json
{
  "mcpServers": {
    "ubixcollie": {
      "command": "/path/to/ubixcollie/.venv/bin/ubixcollie",
      "args": ["serve", "policy-docs"],
      "env": {
        "UBIXCOLLIE_DSN": "host=localhost dbname=collie user=collie",
        "UBIXCOLLIE_EMBED_URL": "http://localhost:11434/v1",
        "UBIXCOLLIE_EMBED_MODEL": "nomic-embed-text",
        "UBIXCOLLIE_EMBED_QUERY_PREFIX": "search_query: ",
        "UBIXCOLLIE_EMBED_DOCUMENT_PREFIX": "search_document: "
      }
    }
  }
}
```

The server has **no authentication**. Over HTTP it listens on 127.0.0.1 by default. Put
it behind something that authenticates callers and decides who may use which tool (an
MCP gateway such as uBixGate) before anyone else can reach it.

## Your own documents

Documents can come from URLs (PDF, HTML or Markdown) or from local files and folders:

```toml
name = "help-center"
description = "customer help articles: accounts, billing, refunds, troubleshooting"

[[document]]
id = "refund-policy"
title = "Refund policy"
path = "exports/refund-policy.md"
url = "https://help.example.com/refunds"   # optional: shown in citations

[[folder]]
path = "exports/articles"                  # every .md, .html, .htm, .txt and .pdf below
```

Paths are relative to the collection file. Markdown keeps its headings and pipe tables.
HTML keeps `h1` to `h6`, lists and tables, and leaves out navigation, headers, footers,
forms and scripts. Markdown and HTML have no pages, so their citations name the section
and give page 1.

**Keep collection files for private documents outside this repository.** Anything
committed here is public, and a collection file names its documents and where they live.
Point `UBIXCOLLIE_COLLECTIONS`, `UBIXCOLLIE_DATA` and `UBIXCOLLIE_EVALS` at folders of
your own.

## Measure retrieval

An eval file, `evals/<collection>.jsonl`, holds questions with the passage each needs:

```json
{"id": "refund-window", "question": "How long do customers have to ask for a refund?",
 "document": "refund-policy", "section": "Eligibility", "value": "30 days"}
```

```
ubixcollie eval policy-docs                     # scores vector, keyword and hybrid
ubixcollie eval policy-docs --min-recall 0.8    # exits 1 if hybrid hit@5 is below 0.8
```

| Score | Meaning |
|---|---|
| hit@1 | The first result is the expected passage (document, and a section path containing `section`) |
| hit@5 | The expected passage is in the first five: the retrieval rate |
| MRR | Mean of 1 / rank of the first expected passage |
| value@5 | For questions with a `value`, an expected passage in the first five contains it |

Each run is saved to `data/<collection>/evals/` with the model and chunk settings, so two
runs can be compared.

### First results

`evals/policy-docs.jsonl` has 30 questions, five per document, each with an exact value
to find. With nomic-embed-text served locally, PostgreSQL 18 and pgvector 0.8:

| Mode | hit@1 | hit@5 | MRR | value@5 |
|---|---|---|---|---|
| vector | 0.73 | 0.90 | 0.80 | 0.86 |
| keyword | 0.20 | 0.57 | 0.33 | 0.50 |
| hybrid | 0.60 | 0.90 | 0.70 | 0.79 |

What this says, honestly:

- On these questions, which are written in plain language, **vector search alone ranks
  best**. Hybrid finds the passage as often (hit@5) but puts it first less often.
- Before tuning, hybrid was worse (hit@5 0.80): keyword results at full weight pulled good
  vector results down. Indexing titles, normalizing for chunk length and halving the
  keyword weight brought it level.
- Keyword search earns its place on exact terms: asked for a minimum rating of "BBB-",
  both keyword and hybrid put the one passage with that rule in the top two. The eval set
  has few such questions yet; adding them is the next step before deciding the default.
- The word-overlap stand-in (`hash-256`) scores 0.47 hit@5 with vector search, which is
  what a real embedding model adds.
- 30 questions is a small set: a difference of one or two questions is noise.
