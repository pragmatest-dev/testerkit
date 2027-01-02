"""The config detail pages only view (Y256): each names its file and has no form of its own,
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
    monkeypatch.setattr(services, "_instrument_usage_stats", lambda: {})
    monkeypatch.setattr(parquet.ParquetBackend, "list_runs", lambda _self, **_kw: [])
    return tmp_path


async def test_catalog_lists_every_definition_of_a_type_and_opens_each(
    project: Path,
) -> None:
    """#461: two definitions of one type have a row each, and each row opens its own file."""
    (project / "instruments/bench_dmm.yaml").write_text(
        "manufacturer: B\nmodel: Bench DMM\ntype: dmm\n"
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/instruments")
        await user.should_see("Catalog", retries=50)
        (table,) = user.find(ui.table).elements
        rows = [row for row in table.rows if row.get("status") == "ok"]
        by_id = {row["id"]: row for row in rows}
        assert set(by_id) == {"bench_dmm", "generic_dmm"}
        assert {row["type"] for row in rows} == {"dmm"}
        assert len({row["row_key"] for row in rows}) == 2
        await user.open("/instruments/bench_dmm")
        await user.should_see("instruments/bench_dmm.yaml", retries=50)
        await user.should_see("Bench DMM")
        await user.open("/instruments/generic_dmm")
        await user.should_see("instruments/generic_dmm.yaml", retries=50)


def test_no_new_or_edit_route() -> None:
    """Importing the four packages registers every one of their routes."""
    for package in (fixtures, instruments, parts, stations):
        for name in ("new", "edit"):
            assert importlib.util.find_spec(f"{package.__name__}.{name}") is None


async def test_view_pages_with_broken_files(project: Path) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/stations/good")
        await user.should_see("stations/good.yaml", retries=50)
        await user.should_see(kind=ui.button, content="Edit")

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


# One broken file at a time, in every way a file can be broken.
_BROKEN = {
    "syntax": b"name: [\n  bad: :\n",
    "unknown key": b"name: x\nbogus_key: 1\n",
    "not utf-8": b"name: \xff\xfe\n",
    "not a mapping": b"- a\n- b\n",
}
_HEALTHY = {n: t for n, t in _FILES.items() if "bad" not in n and "broken" not in n}
_THIRD = (
    "name: Third bench\ninstruments:\n  dmm:\n    type: dmm\n    mock: true\n"
    "    definition: meter\n"
)


def _cases(broken: bytes) -> dict[str, tuple[dict[str, str | bytes], list[str], str]]:
    """Case name → the files added, the lines Launch shows, an instrument asset page."""
    return {
        "station": ({"stations/bad.yaml": broken}, ["Error: stations/bad.yaml"], ""),
        "station with an asset": (
            {"stations/bad.yaml": broken, "assets/b1.yaml": "station: bad\nserial_number: S1\n"},
            ["Error: stations/bad.yaml"],
            "",
        ),
        "asset": ({"assets/broke.yaml": broken}, ["Error: assets/broke.yaml"], ""),
        "fixture with an asset": (
            {"fixtures/bad.yaml": broken, "assets/f1.yaml": "fixture: bad\nserial_number: F1\n"},
            ["Error: fixtures/bad.yaml"],
            "",
        ),
        "instrument definition": (
            {
                "instruments/meter.yaml": broken,
                "stations/third.yaml": _THIRD,
                "assets/m1.yaml": "instrument: meter\nserial_number: M1\n",
            },
            ["Error: station third is left out: instruments/meter.yaml"],
            "",
        ),
        "base station": (
            {"stations/family.yaml": broken, "stations/child.yaml": "base: family\n"},
            [
                "Error: stations/family.yaml",
                "Error: station child is left out: stations/family.yaml",
            ],
            "",
        ),
        "station built on a template": (
            {
                "stations/family.yaml": "name: Family\n",
                # A file that is not a mapping declares no `base:`, so this case has one.
                "stations/child.yaml": b"base: family\n" + broken,
            },
            ["Error: stations/child.yaml"],
            "",
        ),
        "station no asset names": (
            {
                "stations/bad.yaml": broken,
                "assets/d1.yaml": "instrument: generic_dmm\nserial_number: D1\n",
            },
            ["Error: stations/bad.yaml"],
            "d1",
        ),
    }


def _write(root: Path, files: dict[str, str | bytes]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)


async def test_one_broken_file_leaves_the_pages_working(project: Path) -> None:
    for name in set(_FILES) - set(_HEALTHY):
        (project / name).unlink()
    async with user_simulation(main_file=_MAIN) as user:
        for kind, broken in _BROKEN.items():
            for case, (files, lines, asset) in _cases(broken).items():
                if kind == "not a mapping" and case == "station built on a template":
                    continue
                _write(project, files)
                why = f"{case}, {kind}"

                await user.open("/launch")
                await user.should_see("Start Test", retries=50)
                for line in lines:
                    await user.should_see(line)
                offered = [
                    set(s.options)
                    for s in user.find(kind=ui.select).elements
                    if isinstance(s.options, dict) and "good" in s.options
                ]
                assert offered == [{"good"}], why

                for url in ("/fixtures/jig", "/parts/board"):
                    await user.open(url)
                    await user.should_see("Good bench", retries=50)
                    for line in lines:
                        if line.startswith("Error: station"):
                            await user.should_see(line)

                await user.open("/instruments")
                await user.should_see("Catalog", retries=50)
                for name, line in (
                    ("station with an asset", "Error: stations/bad.yaml"),
                    ("fixture with an asset", "Error: fixtures/bad.yaml"),
                    ("instrument definition", "Error: instruments/meter.yaml"),
                ):
                    if case == name:
                        await user.should_see(line)
                if asset:
                    await user.open(f"/instruments/{asset}")
                    await user.should_see("Linked Stations", retries=50)
                    await user.should_see("Error: stations/bad.yaml")
                elif case == "station with an asset":
                    await user.open("/instruments/b1")
                    await user.should_see("This definition file did not load", retries=50)

                for name in files:
                    (project / name).unlink()
