# Changelog

All notable changes to uBixCollie are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Nothing has been released yet.

## [Unreleased]

### Added

- `ubixcollie fetch`: downloads the documents listed in `collections/<name>.toml` into
  `data/<name>/` and writes `manifest.json` with each document's URL, fetch time, size
  and SHA-256. A failed download is recorded and does not stop the rest.
- `ubixcollie extract`: PDF to page text with pdfplumber. Lines set larger or bolder than
  the body text are marked as heading candidates, tables with ruling lines are kept as
  `[table]` blocks, and running headers, footers and page numbers are removed.
- `ubixcollie chunk`: splits page text into chunks at the document's own headings and
  numbered clauses. A clause or a table is never split; each chunk records document,
  section and pages. See [docs/chunking.md](docs/chunking.md).
- `ubixcollie report`: per-document counts and the chunks most likely to retrieve badly.
- The `policy-docs` collection: seven public investment policy statements.
- `make check`: format, lint, strict type check, prose style, size budget and tests,
  run in CI.
