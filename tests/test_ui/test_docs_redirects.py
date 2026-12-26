"""``docs/redirects.txt``: an old address leads to its new page once the old file is gone."""

from __future__ import annotations

from pathlib import Path

import pytest
from starlette.responses import RedirectResponse

from testerkit.docs_tree import load_redirects, load_sidebar
from testerkit.ui.pages.docs import page


def test_every_old_address_leads_to_a_page_of_the_sidebar() -> None:
    redirects, addresses = load_redirects(), set(load_sidebar().addresses())
    assert len(redirects) > 100
    assert set(redirects.values()) <= addresses
    assert not set(redirects) & addresses


@pytest.mark.parametrize(
    ("files", "moved"),
    [
        (["tests/measurements"], True),  # old file gone, new page written
        (["concepts/data/three-verbs", "tests/measurements"], False),  # old page still there
        ([], False),  # new page not written yet
    ],
)
def test_the_viewer_redirects_only_from_a_gone_page_to_a_written_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, files: list[str], moved: bool
) -> None:
    monkeypatch.setattr(page, "DOCS_DIR", tmp_path)
    for address in files:
        path = tmp_path / f"{address}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# Page\n")
    response = page._moved("concepts/data/three-verbs")
    assert isinstance(response, RedirectResponse) is moved
    if response:
        assert response.headers["location"] == "/docs/tests/measurements"
