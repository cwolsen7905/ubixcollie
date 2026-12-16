# CLAUDE.md

Guidance for Claude Code (or any AI session) working in this repository.

## Where things stand

uBixCollie is the retrieval component of the uBix family: it will index documents, find
the passages that answer a question, and return each with a citation (document, section,
page). It is early. What exists today is the first half of indexing:

- `fetch`: download a collection's source documents and record URL, time and SHA-256.
- `extract`: PDF to page text, with heading and table markup.
- `chunk`: page text to chunks at the document's own structure.
- `report`: a Markdown report on extraction and chunking quality.

Not built yet: embeddings, the database, search, MCP tools, answers, evals. Do not start
them without the maintainer. The vision, requirements, design and roadmap are kept by the
maintainer outside this repo; a session's brief carries what it needs from them.

## Code

Python, one package under `src/ubixcollie/`. `make check` is the gate: `ruff format
--check`, `ruff check`, `mypy` (strict), `prose-check`, `size-check` and `pytest`.
`make setup` creates `.venv` with the package and its dev tools.

| Module | Job |
|---|---|
| `sources` | Read and validate `collections/<name>.toml` |
| `fetch` | Download sources to `data/<collection>/`, write `manifest.json` |
| `extract` | pdfplumber: page text, `#`/`##` heading marks from font size and weight, `[table]` blocks, running headers and footers removed |
| `chunk` | Units (heading, clause, paragraph, table, contents), sections, size limits, overlap. Pure: no I/O, no PDF library |
| `report` | Per-document counts and the worst chunks |
| `cli` | `ubixcollie {fetch,extract,chunk,report,all} COLLECTION` |

Rules for the code:

- **Source documents never go in git.** `data/` is ignored. Fetch them from the URLs in
  `collections/`.
- **Test fixtures are written for the tests**, never copied from the fetched documents.
- **Size budget.** Non-test Python under `src/` stays under 1,500 lines (`make
  size-check`, `make loc`). Prefer deleting code to adding it; raising the budget is the
  maintainer's call.
- **Dependencies.** pdfplumber at run time; ruff, mypy and pytest for development.
  Nothing else without asking, and never a dependency that needs a network service.
  Fetching uses the standard library.
- **The chunker's promise:** a numbered clause or a table is never split between chunks,
  and every chunk carries document, section and pages. Tests check it; keep them.

## This repo is public

Anything committed here is public. Write every doc, comment and commit message for a
stranger:

- No private product names, internal hostnames, private MR numbers, or anyone's working
  notes.
- Planning material lives in the maintainer's private documents, never here, and is
  never copied in. Public docs are written fresh and describe what has shipped.
- The `public-boundary` CI job fails if the tree matches the `PUBLIC_BOUNDARY_PATTERN` CI
  variable (set in project settings, deliberately not in the repo).
- No secrets in the repo.

## Prose style

Applies to the README, docs, comments, commit messages and MR descriptions.

- **No em dashes or en dashes.** Restructure the sentence or use a colon or comma.
  Hyphens in compound words are fine. `make prose-check` enforces it.
- Plain sentences, tables for comparisons, written for someone who has never seen the
  project.
- Honest status labels: say what is experimental, untested or missing.

## Ground rules

- **The maintainer decides scope, stack and naming.** Bring open questions with the
  trade-offs and a recommendation. Ask before adding a dependency or going beyond the
  current scope.
- Work lands on `dev` by merge request. Work on a branch (`feat/<topic>`, `fix/<topic>`,
  `docs/<topic>`, `chore/<topic>`), with Conventional Commit messages
  (`feat(chunk): ...`). Never push to `dev`.
- **Agents never approve their own work.** The `require-approval` job needs a person.
- Every user-visible change gets a `CHANGELOG.md` entry under `[Unreleased]`.
