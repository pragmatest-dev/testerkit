"""The /sequences list shows each sequence with its interface, steps and description."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

_SEQUENCE = """\
description: Buck rails
params: {vin: 5.0}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
  - name: idle
    test: tests/test_rail.py::test_idle
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(_SEQUENCE)
    (tmp_path / "sequences" / "broken.yaml").write_text("steps: [unclosed\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path


async def test_page_lists_a_good_file_and_a_broken_one_as_an_error_row(project: Path) -> None:
    main = Path(__file__).parent / "sequences_page_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/sequences")
        await user.should_see("with problems", retries=50)
        table = next(iter(user.find(kind=ui.table).elements))
        by_id = {row["id"]: row for row in table.rows}
        assert by_id["buck"]["interface"] == "buck(vin=5.0)"
        assert by_id["buck"]["step_count"] == 2
        assert by_id["buck"]["description"] == "Buck rails"
        assert by_id["broken"]["status"] == "error"
