from __future__ import annotations

from ubixcollie.chunk import ChunkConfig, chunk_document
from ubixcollie.formats import html_pages, markdown_pages

MARKDOWN = """---
title: Refunds
---
# Refunds and Returns

Customers can ask for a refund within 30 days. See [the form](https://example.test/form).

## Eligibility

1. The item was bought from us.
2. The receipt or order number is available.

| Plan | Refund window |
|------|---------------|
| Basic | 14 days |
| Plus | 30 days |

Account Settings
================

```
# not a heading
```
"""


def test_markdown_headings_tables_links_and_code() -> None:
    (page,) = markdown_pages(MARKDOWN)
    lines = page.text.split("\n")
    assert page.number == 1
    assert "title: Refunds" not in page.text
    assert "# Refunds and Returns" in lines
    assert "Customers can ask for a refund within 30 days. See the form." in lines
    assert "[table]" in lines
    assert "Plan | Refund window" in lines
    assert "Basic | 14 days" in lines
    assert not any(line.startswith("|---") for line in lines)
    assert "# Account Settings" in lines
    assert "\\# not a heading" in lines


def test_markdown_chunks_by_heading() -> None:
    chunks = chunk_document("refunds", markdown_pages(MARKDOWN), ChunkConfig(min_chars=10))
    sections = [c.section for c in chunks]
    assert "Refunds and Returns > Eligibility" in sections
    (elig,) = [c for c in chunks if c.section.endswith("Eligibility")]
    assert "2. The receipt" in elig.text
    assert "Plus | 30 days" in elig.text


HTML = """<!doctype html><html><head><title>Help centre: passwords</title><style>p{}</style>
</head><body>
<nav><a href="/">Home</a> <a href="/help">Help</a></nav>
<main>
<h1>Reset your password</h1>
<p>If you forgot your password, you can reset it from the sign-in page.</p>
<h2>Steps</h2>
<ol><li>Open the sign-in page.</li><li>Choose <b>Forgot password</b>.</li></ol>
<ul><li>Links expire after 24 hours.</li></ul>
<table><tr><th>Error</th><th>Meaning</th></tr><tr><td>E-401</td><td>Link expired</td></tr></table>
<script>track()</script>
</main>
<footer>Copyright</footer>
</body></html>"""


def test_html_to_markup() -> None:
    (page,) = html_pages(HTML)
    lines = page.text.split("\n")
    assert "# Reset your password" in lines
    assert "## Steps" in lines
    assert "1. Open the sign-in page." in lines
    assert "2. Choose Forgot password." in lines
    assert "• Links expire after 24 hours." in lines
    assert lines[-4:] == ["[table]", "Error | Meaning", "E-401 | Link expired", "[/table]"]
    for gone in ("Home", "track()", "Copyright", "p{}", "Help centre"):
        assert gone not in page.text


def test_html_chunks_cite_the_heading() -> None:
    chunks = chunk_document("pw", html_pages(HTML), ChunkConfig(min_chars=10))
    (steps,) = [c for c in chunks if "Open the sign-in" in c.text]
    assert steps.section == "Reset your password > Steps"
    assert "E-401 | Link expired" in steps.text


def test_a_head_left_open_does_not_hide_the_page() -> None:
    (page,) = html_pages(
        "<html><head><title>Lost title</title><body><h1>Kept</h1><p>Body text.</p>"
    )
    assert "# Kept" in page.text and "Body text." in page.text
    assert "Lost title" not in page.text
