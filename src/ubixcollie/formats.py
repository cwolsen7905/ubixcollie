"""Markdown and HTML to the page markup the chunker reads (see ``extract``).

Neither format has pages, so a document is one page: citations name its section.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

from .model import TABLE_CLOSE, TABLE_OPEN, Page

_FRONT_MATTER = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_TABLE_RULE = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")
_FENCE = re.compile(r"^(```|~~~)")


def _cells(line: str) -> str:
    return " | ".join(c.strip() for c in line.strip().strip("|").split("|"))


def markdown_pages(text: str) -> list[Page]:
    """Markdown keeps its # headings; pipe tables become [table] blocks; links keep text."""
    lines = _FRONT_MATTER.sub("", text.replace("\r\n", "\n")).split("\n")
    out: list[str] = []
    in_code = in_table = False
    for i, raw in enumerate(lines):
        line = raw.rstrip()
        if _FENCE.match(line.strip()):
            in_code = not in_code
            continue
        if in_code:
            # A "#" in code is not a heading.
            out.append("\\" + line if line.lstrip().startswith("#") else line)
            continue
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if line.lstrip().startswith("|"):
            if not in_table:
                if not _TABLE_RULE.match(nxt):
                    out.append(_LINK.sub(r"\1", line))
                    continue
                out.append(TABLE_OPEN)
                in_table = True
            if not _TABLE_RULE.match(line.strip()):
                out.append(_cells(_LINK.sub(r"\1", line)))
            continue
        if in_table:
            out.append(TABLE_CLOSE)
            in_table = False
        if line.strip() and re.fullmatch(r"=+|-+", nxt) and not line.lstrip().startswith("#"):
            out.append(("# " if nxt.startswith("=") else "## ") + line.strip())
            continue
        if re.fullmatch(r"\s*(=+|-+)\s*", line) and out and out[-1].startswith("#"):
            continue  # the underline of a setext heading
        out.append(_LINK.sub(r"\1", line))
    if in_table:
        out.append(TABLE_CLOSE)
    return [Page(1, "\n".join(out).strip("\n"))]


_SKIP = {
    "head",
    "title",
    "script",
    "style",
    "noscript",
    "svg",
    "nav",
    "header",
    "footer",
    "form",
    "template",
}
_BLOCK = {
    "p", "div", "section", "article", "main", "br", "li", "dt", "dd", "blockquote", "pre",
    "ul", "ol", "dl", "hr", "figure", "figcaption", "details", "summary", "aside",
}  # fmt: skip


class _HTML(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.buf: list[str] = []
        self.skip = 0
        self.lists: list[list[int]] = []  # per open list: [is_ordered, next number]
        self.rows: list[list[str]] | None = None
        self.cell: list[str] | None = None
        self.prefix = ""

    def flush(self) -> None:
        text = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        self.buf = []
        if text:
            self.lines.append(self.prefix + text)
        self.prefix = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "body":
            self.skip = 0  # the body ends the head, even when </head> was left out
        if tag in _SKIP:
            self.skip += 1
        if self.skip:
            return
        if tag == "table":
            self.flush()
            self.rows = []
        elif self.rows is not None:
            if tag == "tr":
                self.rows.append([])
            elif tag in ("td", "th"):
                self.cell = []
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.flush()
            self.prefix = "#" * int(tag[1]) + " "
        elif tag in ("ul", "ol"):
            self.flush()
            self.lists.append([tag == "ol", 1])
        elif tag == "li":
            self.flush()
            if self.lists and self.lists[-1][0]:
                self.prefix = f"{self.lists[-1][1]}. "
                self.lists[-1][1] += 1
            else:
                self.prefix = "• "
        elif tag in _BLOCK:
            self.flush()
            if tag == "p":
                self.lines.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if self.rows is not None:
            if tag in ("td", "th") and self.cell is not None and self.rows:
                self.rows[-1].append(re.sub(r"\s+", " ", "".join(self.cell)).strip())
                self.cell = None
            elif tag == "table":
                rows = [" | ".join(c for c in r if c) for r in self.rows]
                rows = [r for r in rows if r]
                if rows:
                    self.lines += [TABLE_OPEN, *rows, TABLE_CLOSE]
                self.rows = None
            return
        if tag in ("ul", "ol") and self.lists:
            self.lists.pop()
        if re.fullmatch(r"h[1-6]", tag) or tag in _BLOCK:
            self.flush()

    def handle_data(self, data: str) -> None:
        if self.skip:
            return
        if self.rows is not None:
            if self.cell is not None:
                self.cell.append(data)
            return
        self.buf.append(data)


def html_pages(text: str) -> list[Page]:
    """HTML: h1 to h6 become # headings, list items clauses, tables [table] blocks.
    The <head> (its <title> included), navigation, headers, footers, forms and scripts are
    left out: the collection file gives the title."""
    parser = _HTML()
    parser.feed(text)
    parser.close()
    parser.flush()
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(parser.lines)).strip("\n")
    return [Page(1, body)]
