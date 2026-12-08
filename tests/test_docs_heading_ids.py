"""The in-app docs viewer gives headings the ids GitHub and pragmatest.com give them.

Expected ids below are the output of ``github-slugger`` (the library behind
``rehype-slug``) for the same heading text, so an anchor link works the same in
every place a docs page is shown.
"""

from __future__ import annotations

import re

import pytest

from testerkit.ui.pages.docs.heading_ids import github_slug, render_docs_html

# Heading markdown -> the ids ``rehype-slug`` (github-slugger, the pipeline pragmatest.com and
# GitHub use) gave it. Pinned from a run of the real remark/rehype pipeline over each case; they are
# fixtures, not computed here, so this test cannot agree with a wrong rule by construction.
_PIPELINE_IDS = [
    ("## A/B — two sites", ["ab--two-sites"]),
    ("## What's new?", ["whats-new"]),
    ("## Café déjà vu", ["café-déjà-vu"]),
    ("## C++ & Rust (v2.0)", ["c--rust-v20"]),
    ("## under_score_ and-dash", ["under_score_-and-dash"]),
    ("## Step 1: install", ["step-1-install"]),
    ("## 100% sure", ["100-sure"]),
    ("## a – b", ["a--b"]),
    ("## Layer ② x", ["layer--x"]),
    ("## x² y", ["x-y"]),
    ("## ½ cup", ["-cup"]),
    ("## Ⅻ roman", ["ⅻ-roman"]),
    ("## `stations/<id>.yaml`", ["stationsidyaml"]),
    ("## Station — `stations/<id>.yaml`", ["station--stationsidyaml"]),
    (
        "## `testerkit export <run_id> -f <format> -o <dir>`",
        ["testerkit-export-run_id--f-format--o-dir"],
    ),
    ("## `Outcome` enum", ["outcome-enum"]),
    ("## [Linked *title*](other.md) here", ["linked-title-here"]),
    ("## Raw <b>html</b> tag", ["raw-html-tag"]),
    ("## Escaped \\*star\\* and &amp; entity", ["escaped-star-and--entity"]),
    ("## `a` and `b`", ["a-and-b"]),
    ("## Trailing hashes ##", ["trailing-hashes"]),
    ("## snake_case_name and __bold__", ["snake_case_name-and-bold"]),
    ("## Foo\n\n## Foo\n\n## Foo\n\n## foo-1", ["foo", "foo-1", "foo-2", "foo-1-1"]),
]


def _ids(markdown: str) -> list[str]:
    return re.findall(r'<h\d id="([^"]*)"', render_docs_html(markdown))


@pytest.mark.parametrize(("markdown", "expected"), _PIPELINE_IDS)
def test_heading_ids_equal_the_real_pipeline(markdown: str, expected: list[str]) -> None:
    assert _ids(markdown) == expected


def test_slug_drops_other_numbers_and_keeps_decimal_and_letter_numbers() -> None:
    assert github_slug("Layer ② x²½") == "layer--x"
    assert github_slug("Ⅻ 12") == "ⅻ-12"


def test_duplicate_headings_get_numeric_suffixes() -> None:
    # github-slugger: Foo, Foo, Foo, foo-1 -> foo, foo-1, foo-2, foo-1-1
    markdown = "## Foo\n\n## Foo\n\n## Foo\n\n## foo-1\n"
    assert _ids(markdown) == ["foo", "foo-1", "foo-2", "foo-1-1"]


def test_ids_restart_for_each_page() -> None:
    assert _ids("## Foo\n") == ["foo"]
    assert _ids("## Foo\n") == ["foo"]
    assert _ids("## Bar\n\n## Foo\n") == ["bar", "foo"]
