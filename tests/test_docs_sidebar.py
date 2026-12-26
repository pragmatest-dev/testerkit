"""``docs/sidebar.txt`` is the one statement of the docs' headings, topics and pages."""

import pytest

from testerkit.docs_tree import doc_sections, load_sidebar, parse_sidebar

_SMALL = """\
# a comment
Get started
  get-started/index: Overview
  + get-started/tutorial/index: Tutorial
    get-started/tutorial/plain-test: 1. A plain pytest test
  + Comparisons
    get-started/testerkit-vs-openhtf: TesterKit vs OpenHTF

[Test design]
Tests
  tests/tests: Tests
    tests/write-a-test: Write a test
"""


def test_the_format_states_headings_topics_pages_and_what_stands_under_what() -> None:
    first, second = parse_sidebar(_SMALL).topics
    assert (first.title, first.heading) == ("Get started", None)
    assert (second.title, second.heading) == ("Tests", "Test design")
    overview, tutorial, comparisons = first.pages
    assert (overview.address, overview.fold) == ("get-started/index", False)
    assert tutorial.fold and tutorial.pages[0].title == "1. A plain pytest test"
    assert comparisons.address is None and comparisons.fold
    assert [p.address for p in second.pages[0].pages] == ["tests/write-a-test"]


@pytest.mark.parametrize(
    "line", ["  no address here", "      tests/too-deep: Too deep", "  tests/tests Tests"]
)
def test_a_line_that_is_not_in_the_format_is_refused(line: str) -> None:
    with pytest.raises(ValueError, match="line 3"):
        parse_sidebar(f"Tests\n  tests/tests: Tests\n{line}\n")


def test_the_shipped_sidebar_lists_each_address_once() -> None:
    addresses = load_sidebar().addresses()
    assert len(addresses) == len(set(addresses)) > 200
    assert doc_sections()[:2] == ("get-started", "tests") and "integrations" in doc_sections()
