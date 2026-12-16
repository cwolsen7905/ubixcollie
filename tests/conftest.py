from __future__ import annotations

from pathlib import Path

import pytest

from ubixcollie.model import Page

FIXTURES = Path(__file__).parent / "fixtures"


def pages_from(text: str) -> list[Page]:
    """Pages from fixture text: a form feed starts a new page."""
    return [Page(n, t) for n, t in enumerate(text.split("\f"), start=1)]


@pytest.fixture
def numbered_policy() -> list[Page]:
    return pages_from((FIXTURES / "numbered_policy.txt").read_text())
