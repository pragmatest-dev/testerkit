"""The in-app docs viewer gives headings the ids GitHub and pragmatest.com give them.

Expected ids below are the output of ``github-slugger`` (the library behind
``rehype-slug``) for the same heading text, so an anchor link works the same in
every place a docs page is shown.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from testerkit.ui.pages.docs.heading_ids import HeadingSlugger, github_slug, render_docs_html

_GITHUB_SLUGGER = [
    ("A/B — two sites", "ab--two-sites"),
    ("Verify with no limit — the phase decides", "verify-with-no-limit--the-phase-decides"),
    ("What's new?", "whats-new"),
    ("Café déjà vu", "café-déjà-vu"),
    ("C++ & Rust (v2.0)", "c--rust-v20"),
    ("under_score_ and-dash", "under_score_-and-dash"),
    ("Step 1: install", "step-1-install"),
    ("100% sure", "100-sure"),
    ("2024-01 notes", "2024-01-notes"),
    ("a – b", "a--b"),
]


@pytest.mark.parametrize(("text", "expected"), _GITHUB_SLUGGER)
def test_slug_matches_github_slugger(text: str, expected: str) -> None:
    assert github_slug(text) == expected


def _ids(markdown: str) -> list[str]:
    return re.findall(r'<h\d id="([^"]*)"', render_docs_html(markdown))


def test_rendered_heading_ids_follow_github_rule() -> None:
    markdown = "\n".join(
        [
            "# A/B — two sites",
            "## `Outcome` enum",
            "### What's new?",
            "## [Linked *title*](other.md) here",
            "",
        ]
    )
    assert _ids(markdown) == [
        "ab--two-sites",
        "outcome-enum",
        "whats-new",
        "linked-title-here",
    ]


def test_duplicate_headings_get_numeric_suffixes() -> None:
    # github-slugger: Foo, Foo, Foo, foo-1 -> foo, foo-1, foo-2, foo-1-1
    markdown = "## Foo\n\n## Foo\n\n## Foo\n\n## foo-1\n"
    assert _ids(markdown) == ["foo", "foo-1", "foo-2", "foo-1-1"]


def test_ids_restart_for_each_page() -> None:
    assert _ids("## Foo\n") == ["foo"]
    assert _ids("## Foo\n") == ["foo"]
    assert _ids("## Bar\n\n## Foo\n") == ["bar", "foo"]


def test_every_docs_page_renders_the_ids_its_links_are_checked_against() -> None:
    """The in-app viewer's ids equal the ids ``test_docs_accuracy`` resolves links against."""
    docs = Path(__file__).resolve().parent.parent / "docs"
    heading = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t]*$", re.MULTILINE)
    fenced = re.compile(r"^(```|~~~).*?^\1[ \t]*$", re.MULTILINE | re.DOTALL)
    for page in sorted(docs.rglob("*.md")):
        if "_internal" in page.relative_to(docs).parts:
            continue
        text = page.read_text()
        slugger = HeadingSlugger()
        scanned = [slugger.id_for(m[1]) for m in heading.finditer(fenced.sub("", text))]
        assert _ids(text) == scanned, page.relative_to(docs)
