"""A value that can never be right is refused with one message by ``validate``, by the loader a
run uses, by a save over HTTP and MCP and by the editor; a file that already holds one can be
opened and repaired.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit import store
from testerkit.api.app import create_api_router
from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.editing import SetValue, Workspace
from testerkit.mcp import tools as mcp_tools
from testerkit.models.capability import FUNCTION_UNITS
from testerkit.schema_export import FileType
from testerkit.ui.editor import changes
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.assets import editor_data as assets
from testerkit.ui.pages.fixtures import editor_data as fixtures
from testerkit.ui.pages.instruments import editor_data as instruments
from testerkit.ui.pages.parts import editor_data as parts
from testerkit.ui.pages.stations import editor_data as stations
from testerkit.validation import yaml_errors

_METER = """\
manufacturer: A
model: M1
type: dmm
channels: {"1": {terminals: [hi, lo]}}
capabilities:
- function: ac_voltage
  direction: input
  signals:
    voltage:
      range: {low: 0.1, high: 100, unit: V}
      accuracy: {pct_reading: 1}
      resolution: {digits: 6}
"""
_STATION = """\
instruments:
  dmm: {type: dmm, definition: meter, mock: true, mock_config: {read: {nominal: 1, sigma: 0.1}}}
  mux: {type: switch, definition: matrix, mock: true}
"""
_FIXTURE = """\
connections:
  v:
    net: V
    instrument_role: dmm
    instrument_channel: "1"
    instrument_terminal: hi
    route: {switch_role: mux, channels: [ch1], settling_seconds: 0.005}
"""
_FILES = {
    "testerkit.yaml": "name: example\n",
    "instruments/meter.yaml": _METER,
    "instruments/matrix.yaml": (
        "manufacturer: A\nmodel: S1\ntype: switch\nchannels: {ch1: {}, ch2: {}}\n"
    ),
    "stations/bench.yaml": _STATION,
    "fixtures/jig.yaml": _FIXTURE,
    "parts/board.yaml": (
        "pins: {V: {designator: J1, net: V}}\n"
        "characteristics:\n"
        "  v: {function: dc_voltage, direction: output, unit: V, pin: V,\n"
        "      bands: [{nominal: 5, when: {temperature: {low: 0, high: 50}}}]}\n"
    ),
    "assets/one.yaml": (
        'instrument: meter\nserial_number: "1"\ncal_last: 2026-01-31\ncal_due: 2027-01-31\n'
    ),
}
_FOLDERS = {
    "instrument": "instruments",
    "station": "stations",
    "fixture": "fixtures",
    "part": "parts",
}
_IDS = {
    "instrument": "meter",
    "station": "bench",
    "fixture": "jig",
    "asset": "one",
    "part": "board",
}


@dataclass(frozen=True)
class Case:
    kind: FileType
    good: str
    bad: str
    field: str
    problem: str
    type_it: Callable[[Any], Any]
    """The same bad value typed into the editor of the kind."""


def _signal(key: str, value: Any) -> Callable[[Any], Any]:
    return lambda ed: ed.signal(0, "changed", lambda s: s.update({key: value}))


_CASES = {
    "range": Case(
        "instrument",
        "low: 0.1, high: 100",
        "low: 9000, high: 1",
        "capabilities.0.signals.voltage.range",
        "the range starts at 9000 V and ends at 1 V, below its start",
        _signal("range", {"low": 9000, "high": 1, "unit": "V"}),
    ),
    "band": Case(
        "instrument",
        "      resolution: {digits: 6}\n",
        "      resolution: {digits: 6}\n      bands: [{when: {frequency: {low: 9, high: 1}}}]\n",
        "capabilities.0.signals.voltage.bands.0.when.frequency",
        "the range starts at 9 and ends at 1, below its start",
        _signal("bands", [{"when": {"frequency": {"low": 9, "high": 1}}}]),
    ),
    "part_when": Case(
        "part",
        "low: 0, high: 50",
        "low: 60, high: 50",
        "characteristics.v.bands.0.when.temperature",
        "the range starts at 60 and ends at 50, below its start",
        lambda ed: ed.condition("v", 0, "temperature", "low", "60"),
    ),
    "accuracy": Case(
        "instrument",
        "pct_reading: 1",
        "pct_reading: -1",
        "capabilities.0.signals.voltage.accuracy.pct_reading",
        "`pct_reading: -1` is below zero; an accuracy is 0 or more",
        lambda ed: ed.accuracy(0, "pct_reading", -1),
    ),
    "resolution": Case(
        "instrument",
        "digits: 6",
        "digits: -6",
        "capabilities.0.signals.voltage.resolution.digits",
        "`digits: -6` is below zero; a resolution is 0 or more",
        _signal("resolution", {"digits": -6}),
    ),
    "unit": Case(
        "instrument",
        "unit: V}",
        "unit: A}",
        "capabilities.0.signals.voltage.range.unit",
        "ac_voltage is read in V, and 'A' is a unit of current",
        lambda ed: ed.range_value(0, "unit", "A"),
    ),
    "spread": Case(
        "station",
        "sigma: 0.1",
        "sigma: -1",
        "instruments.dmm.mock_config.read.sigma",
        "`sigma: -1` is below zero; the spread of a simulated reading is 0 or more",
        lambda ed: ed.reading("dmm", "read", "1", "-1"),
    ),
    "calibration": Case(
        "asset",
        "cal_due: 2027-01-31",
        "cal_due: 2025-01-31",
        "cal_due",
        "calibration is due on 2025-01-31, before it was last done on 2026-01-31",
        lambda ed: ed.value("cal_due", "2025-01-31"),
    ),
    "empty_route": Case(
        "fixture",
        "channels: [ch1]",
        "channels: []",
        "connections.v.route.channels",
        "the switch route closes no channel",
        lambda ed: ed.route("v", "channels", "", None),
    ),
    "twice": Case(
        "fixture",
        "channels: [ch1]",
        "channels: [ch1, ch1]",
        "connections.v.route.channels",
        "the switch route names channel 'ch1' twice",
        lambda ed: ed.route("v", "channels", "ch1, ch1", None),
    ),
    "wait": Case(
        "fixture",
        "settling_seconds: 0.005",
        "settling_seconds: -0.005",
        "connections.v.route.settling_seconds",
        "`settling_seconds: -0.005` is a wait below zero",
        lambda ed: ed.route("v", "settling_seconds", "-0.005", None),
    ),
    "switch_channel": Case(
        "fixture",
        "channels: [ch1]",
        "channels: [ch9]",
        "connections.v.route.channels",
        "`mux` (matrix) has no channel 'ch9'; it has ch1, ch2",
        lambda ed: ed.route("v", "channels", "ch9", None),
    ),
    "instrument_channel": Case(
        "fixture",
        'instrument_channel: "1"',
        'instrument_channel: "9"',
        "connections.v.instrument_channel",
        "`dmm` (meter) has no channel '9'; it has 1",
        lambda ed: ed.set_wire("v", {"instrument_channel": "9"}, None),
    ),
    "terminal": Case(
        "fixture",
        "instrument_terminal: hi",
        "instrument_terminal: signal",
        "connections.v.instrument_terminal",
        "channel '1' of `dmm` (meter) has no terminal 'signal'; it has hi, lo",
        lambda ed: ed.set_wire("v", {"instrument_terminal": "signal"}, None),
    ),
}


def _project(root: Path) -> None:
    for name, text in _FILES.items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _path(root: Path, case: Case) -> Path:
    folder = _FOLDERS.get(case.kind, "assets")
    return root / folder / f"{_IDS[case.kind]}.yaml"


def _editor(root: Path, case: Case) -> Any:
    ws = Workspace(root)
    name = _IDS[case.kind]
    ws.open(case.kind, name)
    if case.kind == "instrument":
        return instruments.Editor(instruments.Instrument(ws, name))
    if case.kind == "station":
        return stations.Editor(stations.Station(ws, name))
    if case.kind == "asset":
        return assets.Editor(ws, name)
    if case.kind == "part":
        return parts.Editor(parts.Part(ws, name))
    return fixtures.Editor(fixtures.Fixture(ws, name))


def _as_a_run_loads(root: Path, case: Case) -> None:
    if case.kind == "instrument":
        store.resolve_catalog_ref("meter", project_root=root)
    elif case.kind == "station":
        store.load_station(_path(root, case))
    elif case.kind == "asset":
        store.check_assets(root)
    elif case.kind == "part":
        store.get_part("board", project_root=root)
    else:
        station = store.load_station(root / "stations" / "bench.yaml")
        fixture = store.load_fixture(_path(root, case))
        store.check_fixture_fit(fixture, [], station, project_root=root)


@pytest.mark.parametrize("name", _CASES)
def test_one_message_everywhere_and_the_file_can_be_repaired(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = _CASES[name]
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    path = _path(tmp_path, case)
    good = path.read_text(encoding="utf-8")
    assert case.good in good
    bad = good.replace(case.good, case.bad)

    def said(file: Any, field: str, problem: str, fix: str) -> str:
        return str(ConfigError(file=file, field=field, problem=problem, fix=fix))

    # typed into the editor, the value is not taken
    with pytest.raises(Refused) as typed:
        case.type_it(_editor(tmp_path, case))
    shown = path.relative_to(tmp_path)

    # the same from a save, which writes nothing
    ident = _IDS[case.kind]
    app = FastAPI()
    app.include_router(create_api_router())
    got = mcp_tools.testerkit_tool(action="get", type=case.kind, id=ident, project=str(tmp_path))
    content = json.loads(json.dumps(yaml.safe_load(bad), default=str))  # dates as text
    version = got["version"]
    http = TestClient(app).post(
        f"/api/save/{case.kind}/{ident}",
        json={"content": content, "version": version, "project": str(tmp_path)},
    )
    mcp = mcp_tools.testerkit_tool(
        action="save",
        type=case.kind,
        id=ident,
        content=content,
        version=version,
        project=str(tmp_path),
    )
    assert http.status_code == 422
    assert http.json() == mcp
    (found,) = mcp["problems"]
    fix = found["fix"]
    assert (found["field"], found["problem"]) == (case.field, case.problem)
    assert str(typed.value) == changes.in_view(ConfigError(problem=case.problem, fix=fix))
    assert Path(found["file"]).resolve() == path.resolve()
    assert path.read_text(encoding="utf-8") == good

    # and from a file written by hand
    path.write_text(bad, encoding="utf-8")
    line = said(path.resolve(), case.field, case.problem, fix)
    failed = {r.file: r.errors for r in validate_project(tmp_path).files if r.status == "failed"}
    assert failed[str(shown)] == [line], failed
    # a station that uses a broken instrument definition fails too, and names the file to fix
    others = [errors for file, errors in failed.items() if file != str(shown)]
    waits = f"fix {shown.as_posix()} first: this file needs it"
    assert all(len(errors) == 1 and waits in errors[0] for errors in others), failed
    with pytest.raises(ConfigError) as ran:
        _as_a_run_loads(tmp_path, case)
    assert str(ran.value) == line

    # which the page names and shows, also when the file does not load for it
    ws = Workspace(tmp_path)
    assert changes.impossible(ws, case.kind, ident)
    loads = not yaml_errors(path, file_type=case.kind, project_root=tmp_path)
    assert loads or changes.repairable(ws, case.kind, ident)

    # which opens, takes an unrelated change and then the repair
    editor = _editor(tmp_path, case)
    ws = editor.ws
    unrelated = "location" if case.kind == "asset" else "description"
    editor.commit("note", [SetValue(kind=case.kind, id=ident, path=(unrelated,), value="x")])
    editor.commit(
        "repair",
        [
            SetValue(kind=case.kind, id=ident, path=(key,), value=value)
            for key, value in yaml.safe_load(good).items()
        ],
    )
    assert ws.problems() == []
    ws.save()
    assert validate_project(tmp_path).failed == 0


def test_a_route_that_does_not_load_does_not_hide_a_missing_channel(tmp_path: Path) -> None:
    _project(tmp_path)
    second = (
        "  w:\n    net: W\n    instrument_role: dmm\n    route: {switch_role: mux, channels: []}\n"
    )
    (tmp_path / "fixtures" / "jig.yaml").write_text(_FIXTURE + second, encoding="utf-8")
    ws = Workspace(tmp_path)
    ws.open("fixture", "jig")
    with pytest.raises(Refused, match="has no channel 'ch9'"):
        fixtures.Editor(fixtures.Fixture(ws, "jig")).route("v", "channels", "ch9", None)


def test_a_value_from_a_base_names_the_base(tmp_path: Path) -> None:
    _project(tmp_path)
    base = tmp_path / "instruments" / "meter.yaml"
    base.write_text(_METER.replace("pct_reading: 1", "pct_reading: -1"), encoding="utf-8")
    (tmp_path / "instruments" / "variant.yaml").write_text("base: meter\n", encoding="utf-8")
    with pytest.raises(ConfigError) as refused:
        store.resolve_catalog_ref("variant", project_root=tmp_path)
    assert refused.value.file == base


def test_equal_ends_are_a_range(tmp_path: Path) -> None:
    _project(tmp_path)
    path = tmp_path / "instruments" / "meter.yaml"
    path.write_text(_METER.replace("low: 0.1, high: 100", "low: 100, high: 100"))
    assert validate_project(tmp_path).failed == 0


def test_the_known_units_are_the_generic_definitions() -> None:
    written: dict[str, set[tuple[str, str]]] = {}
    for path in store.instrument_templates().values():
        for capability in store.load_catalog_entry(path).capabilities:
            name, signal = next(iter(capability.signals.items()))
            assert signal.range is not None
            written.setdefault(capability.function, set()).add((name, signal.range.unit))
    for function, known in FUNCTION_UNITS.items():
        assert written[function] == {known}


def test_an_ac_level_may_be_written_as_datasheets_do(tmp_path: Path) -> None:
    _project(tmp_path)
    units = "name: example\nunits:\n  dBuV: {quantity: level}\n"
    (tmp_path / "testerkit.yaml").write_text(units)
    path = tmp_path / "instruments" / "meter.yaml"
    for unit in ("mV", "Vpp", "mVpp", "dBm", "dB", "dBuV"):
        path.write_text(_METER.replace("unit: V}", f"unit: {unit}}}"))
        assert validate_project(tmp_path).failed == 0, unit


def test_a_file_that_is_not_yaml_says_which_line(tmp_path: Path) -> None:
    _project(tmp_path)
    (tmp_path / "stations" / "x.yaml").write_text("instruments:\n\tdmm: 1\n")
    (result,) = [r for r in validate_project(tmp_path).files if r.status == "failed"]
    assert result.errors == [f"{tmp_path / 'stations' / 'x.yaml'}:2: line 2 is not valid YAML"]
