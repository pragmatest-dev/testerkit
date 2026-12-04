"""Station list and edit pages: the empty state, the base column, the role dropdowns."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.ui.shared import services

_MAIN = Path(__file__).parent / "station_pages_main.py"

_BASE = """\
name: Bench
instruments:
  dmm:
    type: dmm
    mock: true
    definition: generic_dmm
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "generic_dmm.yaml").write_text(
        "manufacturer: A\nmodel: B\ntype: dmm\n"
    )
    return tmp_path


async def test_list_with_no_station_names_the_next_step(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(services, "usage_stats_by", lambda _field: {})
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations")
        await user.should_see("No stations configured or observed.", retries=50)
        await user.should_see("Create a station to define your test equipment setup.", retries=50)


async def test_list_shows_the_base_column(project: Path) -> None:
    stations = project / "stations"
    stations.mkdir()
    (stations / "bench.yaml").write_text(_BASE)
    (stations / "variant.yaml").write_text("name: Variant\nbase: bench\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations")
        await user.should_see(kind=ui.table, retries=50)
        (table,) = user.find(kind=ui.table).elements
        assert "base" in {col["name"] for col in table.columns}
        assert {row["id"]: row["base"] for row in table.rows}["variant"] == "bench"


async def test_edit_page_role_has_type_and_definition_dropdowns(project: Path) -> None:
    stations = project / "stations"
    stations.mkdir()
    (stations / "bench.yaml").write_text(_BASE)
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/bench/edit")
        await user.should_see("Instruments", retries=50)
        options = [list(s.options) for s in user.find(kind=ui.select).elements]
        assert any("dmm" in opts and "psu" in opts for opts in options)
        assert any("generic_dmm" in opts for opts in options)
