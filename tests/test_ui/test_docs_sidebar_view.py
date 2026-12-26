"""The viewer's sidebar shows the written pages of ``docs/sidebar.txt`` and no others."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user import User
from nicegui.testing.user_simulation import user_simulation

from testerkit.docs_tree import parse_sidebar
from testerkit.ui.pages.docs import page
from testerkit.ui.pages.docs.sidebar import written_sidebar

_SIDEBAR = """\
Get started
  get-started/index: Overview
  + get-started/tutorial/index: Tutorial
    get-started/tutorial/plain-test: A plain test
  + Comparisons
    get-started/testerkit-vs-openhtf: TesterKit vs OpenHTF

[Test design]
Tests
  tests/tests: Tests
    tests/write-a-test: Write a test
Limits
  limits/limits: Limits
"""


@asynccontextmanager
async def _viewer() -> AsyncIterator[User]:
    """The viewer's routes, declared here: the simulation drops every module that declared a
    route when it ends, and other tests hold the viewer's classes."""
    async with user_simulation() as user:

        @ui.page("/docs/{section}")
        def section_index(section: str):
            return page.section_index(section)

        @ui.page("/docs/{section}/{page_name:path}")
        def doc_page(section: str, page_name: str):
            return page.doc_page(section, page_name)

        yield user


def _write(root: Path, *addresses: str) -> None:
    for address in addresses:
        path = root / f"{address}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {address}\n")


def test_a_page_with_no_file_and_a_topic_with_no_pages_are_left_out(tmp_path: Path) -> None:
    _write(tmp_path, "get-started/index", "tests/write-a-test")
    get_started, tests = written_sidebar(tmp_path, parse_sidebar(_SIDEBAR)).topics
    assert [e.address for e in get_started.walk()] == ["get-started/index"]
    # the guide of a concept that is not written yet takes its place
    assert [e.address for e in tests.pages] == ["tests/write-a-test"]


async def test_a_written_page_shows_the_sidebar_with_its_topic_open() -> None:
    async with _viewer() as user:
        await user.open("/docs/get-started/index")
        topics = {e.text: e.value for e in user.find(ui.expansion).elements}
        assert topics["Get started"] is True
        assert "Sequences" not in topics or topics["Sequences"] is False


async def test_an_old_address_opens_the_new_page(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(page, "load_redirects", lambda: {"gone/away": "get-started/index"})
    async with _viewer() as user:
        await user.open("/docs/gone/away")
        await user.should_see("Get started")


async def test_an_old_section_keeps_its_own_sidebar() -> None:
    assert "concepts" in page.KNOWN_SECTIONS
    async with _viewer() as user:
        await user.open("/docs/concepts")
        await user.should_see("CONCEPTS")
