"""The config pages only view (Y240): no New or Edit page, each detail page names its file,
and one broken station or part file leaves the fixture page, the part page and Launch working."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from nicegui import app, ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.data.backends import parquet
from testerkit.ui.pages import fixtures, instruments, parts, stations
from testerkit.ui.shared import services

_MAIN = Path(__file__).parent / "config_pages_main.py"

_FILES = {
    "instruments/generic_dmm.yaml": "manufacturer: A\nmodel: B\ntype: dmm\n",
    "stations/good.yaml": (
        "name: Good bench\ninstruments:\n  dmm:\n    type: dmm\n    mock: true\n"
        "    definition: generic_dmm\n"
    ),
    "stations/bad.yaml": "name: bad\nbogus_key: 1\n",
    "parts/board.yaml": "name: Board\n",
    "parts/broken.yaml": "name: broken\nwrong_key: 1\n",
    "fixtures/jig.yaml": (
        "name: Jig\nparts: [board]\nstations: [good]\nconnections:\n  vout_measure:\n"
        "    uut_pin: TP1\n"
        "    instrument_role: dmm\n"
    ),
}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, text in _FILES.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    monkeypatch.chdir(tmp_path)
    # No run history: these pages must not start a runs daemon for a temporary project.
    monkeypatch.setattr(services, "usage_stats_by", lambda _field: {})
    monkeypatch.setattr(parquet.ParquetBackend, "list_runs", lambda _self, **_kw: [])
    return tmp_path


def test_no_new_or_edit_route() -> None:
    """Importing the four packages registers every one of their routes."""
    for package in (fixtures, instruments, parts, stations):
        for name in ("new", "edit"):
            assert importlib.util.find_spec(f"{package.__name__}.{name}") is None


async def test_view_pages_with_broken_files(project: Path) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/good")
        await user.should_see("stations/good.yaml", retries=50)
        await user.should_not_see(kind=ui.button, content="Edit")

        paths = {getattr(route, "path", "") for route in app.routes}
        assert "/stations/{station_id}" in paths

        await user.open("/instruments/generic_dmm")
        await user.should_see("instruments/generic_dmm.yaml", retries=50)

        await user.open("/fixtures/jig")
        await user.should_see("fixtures/jig.yaml", retries=50)
        await user.should_see("Error: stations/bad.yaml")
        await user.should_see("Good bench")
        await user.should_see("vout_measure")

        await user.open("/parts/board")
        await user.should_see("parts/board.yaml", retries=50)
        await user.should_see("Error: stations/bad.yaml")

        await user.open("/launch")
        await user.should_see("Start Test", retries=50)
        await user.should_see("Error: stations/bad.yaml")
        await user.should_see("Error: parts/broken.yaml")
        offered = [s.options for s in user.find(kind=ui.select).elements]
        assert any("good" in options for options in offered)
        assert any("board" in options for options in offered)
