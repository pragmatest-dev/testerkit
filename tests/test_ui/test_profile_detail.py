"""The profile detail page shows what ``profile show``, MCP and ``GET /profiles/{id}`` show."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

_SEQUENCE = """\
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: rail
    description: Rail voltage
    test: tests/test_rail.py::test_rail
  - name: idle
    test: tests/test_rail.py::test_idle
"""
_PROFILE = """\
test_phase: production
sequence: buck
steps:
  rail:
    limits:
      v_rail: {low: 3.25, high: 3.35, unit: V}
  idle: {skip: true, description: Idle current (prod)}
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "sequences").mkdir()
    (tmp_path / "sequences" / "buck.yaml").write_text(_SEQUENCE)
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "prod.yaml").write_text(_PROFILE)
    monkeypatch.chdir(tmp_path)
    return tmp_path


async def test_detail_page_lists_the_steps_with_each_limits_layer(project: Path) -> None:
    main = Path(__file__).parent / "profile_detail_page_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/profiles/prod")
        await user.should_see("production", retries=50)
        tables = list(user.find(ui.table).elements)
        by_step = {row["path"]: row for t in tables for row in t.rows if "path" in row}
        assert "v_rail (profile): 3.25 to 3.35 V" in by_step["rail"]["limits"]
        assert by_step["idle"]["state"] == "skipped by profile prod (profile)"
        assert by_step["rail"]["state"] == ""
        assert by_step["rail"]["description"] == "Rail voltage"
        assert by_step["idle"]["description"] == "Idle current (prod)"
        keys = {row["key"]: row["names"] for t in tables for row in t.rows if "key" in row}
        assert keys == {"rail": "rail", "idle": "idle"}
