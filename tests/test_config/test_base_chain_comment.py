"""``base_chain_comment`` names every file a merged definition was built from (Y218 (34))."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.store import base_chain_comment


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "c.yaml").write_text("name: C\n")
    (tmp_path / "stations" / "b.yaml").write_text("name: B\nbase: c\n")
    (tmp_path / "stations" / "a.yaml").write_text("name: A\nbase: b\n")
    return tmp_path


def test_a_three_file_chain_names_each_file(project: Path) -> None:
    assert base_chain_comment("station", "a") == (
        "# a (stations/a.yaml), built on b (stations/b.yaml), built on c (stations/c.yaml)"
    )


def test_a_definition_built_on_nothing_has_no_comment(project: Path) -> None:
    assert base_chain_comment("station", "c") is None


def test_an_unknown_definition_has_no_comment(project: Path) -> None:
    assert base_chain_comment("station", "nope") is None
