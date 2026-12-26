"""``docs/redirects.txt``: an old address leads to its new page once the old file is gone."""

from __future__ import annotations

from pathlib import Path

import pytest
from starlette.responses import RedirectResponse

from testerkit.docs_tree import docs_dir, load_redirects, load_sidebar
from testerkit.ui.pages.docs import page


def test_every_old_address_leads_to_a_page_of_the_sidebar() -> None:
    redirects, addresses = load_redirects(), set(load_sidebar().addresses())
    assert len(redirects) > 100
    assert set(redirects.values()) <= addresses
    assert not set(redirects) & addresses


def test_every_shipped_page_is_in_the_sidebar_or_leads_to_one_that_is() -> None:
    root = docs_dir()
    pages = {p.relative_to(root).with_suffix("").as_posix() for p in root.rglob("*.md")}
    shipped = {p for p in pages if not p.startswith("_")}
    assert shipped <= set(load_sidebar().addresses()) | set(load_redirects())


@pytest.mark.parametrize(
    ("files", "moved"),
    [
        (["tests/record-a-value"], True),  # old file gone, new page written
        (["concepts/data/three-verbs", "tests/record-a-value"], False),  # old page still there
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
        assert response.headers["location"] == "/docs/tests/record-a-value"
