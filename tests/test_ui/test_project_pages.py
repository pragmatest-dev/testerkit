"""``testerkit serve`` hosts the project's own pages from ``ui/``."""

import logging
from pathlib import Path

import pytest

from testerkit.ui.custom import load_project_pages


def test_pages_load_and_a_broken_one_is_named_and_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.syspath_prepend("unused")  # restores sys.path afterwards
    (tmp_path / "bench_code_of_this_project.py").write_text("NAME = 'bench 1'\n")
    pages = tmp_path / "ui"
    pages.mkdir()
    (pages / "good.py").write_text(
        "from pathlib import Path\n"
        "from bench_code_of_this_project import NAME\n"
        "Path(__file__).with_suffix('.txt').write_text(NAME)\n"
    )
    (pages / "broken.py").write_text("raise ValueError('typo in my page')\n")
    (pages / "_helper.py").write_text("raise ValueError('never loaded')\n")

    with caplog.at_level(logging.ERROR, logger="testerkit.ui.custom"):
        assert load_project_pages(tmp_path) == ["good.py"]

    assert (pages / "good.txt").read_text() == "bench 1"
    assert "ui/broken.py" in caplog.text and "typo in my page" in caplog.text
    assert "never loaded" not in caplog.text


def test_a_project_without_pages_loads_none(tmp_path: Path) -> None:
    assert load_project_pages(tmp_path) == []
