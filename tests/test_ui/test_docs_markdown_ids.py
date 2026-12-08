"""The element the docs viewer renders pages with gives headings GitHub's ids (the ids the site
and anchor links use), so an upgrade that changes how ``ui.markdown`` renders cannot silently
bring back markdown2's own ids."""

from __future__ import annotations

import re
from pathlib import Path

from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.pages.docs.page import _DocsMarkdown

_MAIN = Path(__file__).parent / "docs_markdown_main.py"


async def test_the_docs_markdown_element_renders_github_heading_ids() -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/ids")
        element = next(iter(user.find(_DocsMarkdown).elements))
        html = str(element._props["innerHTML"])
        assert re.findall(r'<h\d id="([^"]*)"', html) == [
            "station--stationsidyaml",
            "layer--x",
            "foo",
            "foo-1",
        ]
        assert isinstance(element, ui.markdown)
