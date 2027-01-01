"""A run's project name is what ``testerkit.yaml`` says, never a guess (issue 442)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.execution._git import get_project_name


@pytest.mark.parametrize(
    ("written", "name"),
    [(None, None), ("name: testerkit\n", "testerkit"), ('name: ""\n', None)],
    ids=["no file", "named testerkit", "empty"],
)
def test_only_a_written_name(tmp_path: Path, written: str | None, name: str | None) -> None:
    if written is not None:
        (tmp_path / "testerkit.yaml").write_text(written)
    assert get_project_name(tmp_path) == name
