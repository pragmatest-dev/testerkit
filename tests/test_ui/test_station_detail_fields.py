"""The station detail page shows a role's definition, resource_name and pinned serial."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

_STATION = """\
name: Bench
instruments:
  dmm:
    type: dmm
    mock: true
    definition: generic_dmm
    resource_name: "TCPIP::10.0.0.7::INSTR"
    serial_number: SN-0042
"""


@pytest.fixture
def station_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    stations = tmp_path / "stations"
    stations.mkdir()
    (stations / "bench.yaml").write_text(_STATION)
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "generic_dmm.yaml").write_text(
        "manufacturer: A\nmodel: B\ntype: dmm\n"
    )
    monkeypatch.chdir(tmp_path)
    return tmp_path


async def test_detail_page_lists_the_new_role_fields(station_project: Path) -> None:
    main = Path(__file__).parent / "station_detail_page_main.py"
    async with user_simulation(main_file=main) as user:
        await user.open("/stations/bench")
        await user.should_see(kind=ui.table, retries=50)
        (table,) = [
            t
            for t in user.find(kind=ui.table).elements
            if "resource_name" in {col["name"] for col in t.columns}
        ]
        columns = {col["name"] for col in table.columns}
        assert {"definition", "resource_name", "pinned_serial"} <= columns
        (row,) = table.rows
        assert row["definition"] == "generic_dmm"
        assert row["resource_name"] == "TCPIP::10.0.0.7::INSTR"
        assert row["pinned_serial"] == "SN-0042"
