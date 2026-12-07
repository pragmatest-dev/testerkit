"""One sparse save for every definition built on ``base:`` (Y218 (96)).

A child file keeps only its own values: saving after a load copies nothing inherited into it,
removing an inherited entry writes ``name: null``, and clearing an inherited plain key writes
``key: null``. The same rules hold for stations, parts, fixtures and instruments.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from ruamel.yaml.comments import CommentedMap

from testerkit.config_errors import ConfigError
from testerkit.store import (
    _write_differences,
    get_catalog_entry,
    get_fixture,
    get_part,
    get_station,
    read_yaml,
    save_catalog_entry,
    save_fixture,
    save_part,
    save_station,
    update_fixture_in_place,
    update_station_in_place,
)
from testerkit.ui.shared import services

_FILES = {
    "stations/family.yaml": """\
name: Family
location: Lab 1
description: shared roles
instruments:
  psu: {type: psu, mock: true}
  dmm: {type: dmm, mock: true}
""",
    "stations/bench.yaml": """\
name: Bench
base: family
hostname: pc-a
instruments:
  scope: {type: oscilloscope, mock: true}
""",
    "parts/family.yaml": """\
name: Family
part_number: FAM-1
driver: drivers.board.Board
pins:
  VOUT: {designator: A1, type: signal}
  GND: {designator: A2, type: ground}
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    bands:
      - value: 3.3
        accuracy: {pct_reading: 3.0}
""",
    "parts/child.yaml": """\
name: Child
base: family
revision: B
""",
    "fixtures/family.yaml": """\
name: Family fixture
uut_resource_name: COM3
description: shared
connections:
  vout: {uut_pin: VOUT, instrument_role: dmm}
  gnd: {uut_pin: GND, instrument_role: dmm}
""",
    "fixtures/board.yaml": """\
name: Board
base: family
""",
    "instruments/family.yaml": """\
manufacturer: Acme
model: M1
type: dmm
description: shared
driver: drivers.acme.M1
channels:
  "1": {}
  "2": {}
""",
    "instruments/variant.yaml": """\
manufacturer: Acme
model: M1
type: dmm
base: family
""",
}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    for name, text in _FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


def _own(project: Path, name: str) -> dict:
    return read_yaml(project / name)


# --- station ---------------------------------------------------------------------------------


def test_station_save_after_load_copies_nothing_inherited(project: Path) -> None:
    station = get_station("bench")
    assert station is not None
    save_station(station)
    own = _own(project, "stations/bench.yaml")
    assert set(own["instruments"]) == {"scope"}
    assert "location" not in own and "description" not in own


def test_station_deleting_an_inherited_role_persists(project: Path) -> None:
    station = get_station("bench")
    assert station is not None
    save_station(
        station.model_copy(
            update={"instruments": {k: v for k, v in station.instruments.items() if k != "psu"}}
        )
    )
    assert _own(project, "stations/bench.yaml")["instruments"]["psu"] is None
    reloaded = get_station("bench")
    assert reloaded is not None
    assert "psu" not in reloaded.instruments and "dmm" in reloaded.instruments


def test_station_clearing_an_inherited_key_persists_as_null(project: Path) -> None:
    station = get_station("bench")
    assert station is not None
    save_station(station.model_copy(update={"location": None}))
    own = _own(project, "stations/bench.yaml")
    assert "location" in own and own["location"] is None
    reloaded = get_station("bench")
    assert reloaded is not None and reloaded.location is None


def test_station_in_place_update_persists_removals_and_clears(project: Path) -> None:
    station = get_station("bench")
    assert station is not None
    changed = station.model_copy(
        update={
            "location": None,
            "instruments": {k: v for k, v in station.instruments.items() if k != "dmm"},
        }
    )
    assert update_station_in_place(changed)
    own = _own(project, "stations/bench.yaml")
    assert own["location"] is None and own["instruments"]["dmm"] is None
    reloaded = get_station("bench")
    assert reloaded is not None
    assert reloaded.location is None and "dmm" not in reloaded.instruments


# --- part ------------------------------------------------------------------------------------


def test_part_save_after_load_copies_nothing_inherited(project: Path) -> None:
    part = get_part("child")
    assert part is not None
    save_part(part)
    own = _own(project, "parts/child.yaml")
    assert "pins" not in own and "characteristics" not in own and "driver" not in own


def test_part_deleting_an_inherited_entry_persists(project: Path) -> None:
    part = get_part("child")
    assert part is not None
    save_part(
        part.model_copy(
            update={
                "characteristics": {},
            }
        )
    )
    assert _own(project, "parts/child.yaml")["characteristics"]["vout"] is None
    reloaded = get_part("child")
    assert reloaded is not None and "vout" not in reloaded.characteristics


def test_part_clearing_an_inherited_key_persists_as_null(project: Path) -> None:
    part = get_part("child")
    assert part is not None
    save_part(part.model_copy(update={"driver": None}))
    own = _own(project, "parts/child.yaml")
    assert "driver" in own and own["driver"] is None
    reloaded = get_part("child")
    assert reloaded is not None and reloaded.driver is None


# --- fixture ---------------------------------------------------------------------------------


def test_fixture_save_after_load_copies_nothing_inherited(project: Path) -> None:
    fixture = get_fixture("board")
    assert fixture is not None
    save_fixture(fixture)
    own = _own(project, "fixtures/board.yaml")
    assert "connections" not in own
    assert "uut_resource_name" not in own and "description" not in own


def test_fixture_deleting_an_inherited_connection_persists(project: Path) -> None:
    fixture = get_fixture("board")
    assert fixture is not None
    save_fixture(
        fixture.model_copy(
            update={"connections": {k: v for k, v in fixture.connections.items() if k != "gnd"}}
        )
    )
    assert _own(project, "fixtures/board.yaml")["connections"]["gnd"] is None
    reloaded = get_fixture("board")
    assert reloaded is not None and set(reloaded.connections) == {"vout"}


def test_fixture_clearing_an_inherited_key_persists_as_null(project: Path) -> None:
    fixture = get_fixture("board")
    assert fixture is not None
    save_fixture(fixture.model_copy(update={"uut_resource_name": None}))
    own = _own(project, "fixtures/board.yaml")
    assert "uut_resource_name" in own and own["uut_resource_name"] is None
    reloaded = get_fixture("board")
    assert reloaded is not None and reloaded.uut_resource_name is None


def test_fixture_in_place_update_persists_connection_removal_and_clear(project: Path) -> None:
    fixture = get_fixture("board")
    assert fixture is not None
    changed = fixture.model_copy(
        update={
            "uut_resource_name": None,
            "connections": {k: v for k, v in fixture.connections.items() if k != "gnd"},
        }
    )
    assert update_fixture_in_place(changed)
    own = _own(project, "fixtures/board.yaml")
    assert own["connections"]["gnd"] is None and own["uut_resource_name"] is None
    reloaded = get_fixture("board")
    assert reloaded is not None
    assert set(reloaded.connections) == {"vout"} and reloaded.uut_resource_name is None


# --- instrument ------------------------------------------------------------------------------


def test_instrument_save_after_load_copies_nothing_inherited(project: Path) -> None:
    entry = get_catalog_entry("variant")
    assert entry is not None
    save_catalog_entry(entry)
    own = _own(project, "instruments/variant.yaml")
    assert "channels" not in own and "driver" not in own and "description" not in own
    assert own["base"] == "family"


def test_instrument_deleting_an_inherited_channel_persists(project: Path) -> None:
    entry = get_catalog_entry("variant")
    assert entry is not None
    save_catalog_entry(
        entry.model_copy(update={"channels": {k: v for k, v in entry.channels.items() if k != "2"}})
    )
    assert _own(project, "instruments/variant.yaml")["channels"]["2"] is None
    reloaded = get_catalog_entry("variant")
    assert reloaded is not None and set(reloaded.channels) == {"1"}


def test_instrument_clearing_an_inherited_key_persists_as_null(project: Path) -> None:
    entry = get_catalog_entry("variant")
    assert entry is not None
    save_catalog_entry(entry.model_copy(update={"driver": None}))
    own = _own(project, "instruments/variant.yaml")
    assert "driver" in own and own["driver"] is None
    reloaded = get_catalog_entry("variant")
    assert reloaded is not None and reloaded.driver is None


def test_fixture_ui_save_does_not_freeze_inherited_values_and_deleting_sticks(
    project: Path,
) -> None:
    fixture = get_fixture("board")
    assert fixture is not None
    connections = {k: v.model_dump() for k, v in fixture.connections.items() if k != "gnd"}
    services.save_fixture("board", {"name": "Board"}, connections)

    own = _own(project, "fixtures/board.yaml")
    assert own["base"] == "family"
    assert own["connections"] == {"gnd": None}
    assert "uut_resource_name" not in own and "description" not in own
    reloaded = get_fixture("board")
    assert reloaded is not None
    assert set(reloaded.connections) == {"vout"} and reloaded.uut_resource_name == "COM3"


# --- one rule for both save paths -------------------------------------------------------------


def test_in_place_removal_of_an_entry_the_file_holds_and_the_base_holds_writes_null(
    project: Path,
) -> None:
    (project / "stations/bench.yaml").write_text(
        "name: Bench\nbase: family\ninstruments:\n  psu: {type: psu, mock: true}\n"
        "  scope: {type: oscilloscope, mock: true}\n"
    )
    station = get_station("bench")
    assert station is not None
    changed = station.model_copy(
        update={"instruments": {k: v for k, v in station.instruments.items() if k != "psu"}}
    )
    assert update_station_in_place(changed)
    assert _own(project, "stations/bench.yaml")["instruments"]["psu"] is None
    reloaded = get_station("bench")
    assert reloaded is not None and "psu" not in reloaded.instruments


def test_in_place_removal_of_every_entry_writes_a_null_per_entry(project: Path) -> None:
    fixture = get_fixture("board")
    assert fixture is not None
    assert update_fixture_in_place(fixture.model_copy(update={"connections": {}}))
    own = _own(project, "fixtures/board.yaml")
    assert own["connections"] == {"vout": None, "gnd": None}
    reloaded = get_fixture("board")
    assert reloaded is not None and reloaded.connections == {}


def test_in_place_clear_of_a_key_the_base_does_not_hold_deletes_it(project: Path) -> None:
    (project / "stations/bench.yaml").write_text(
        "name: Bench\nbase: family\nhostname: pc-a\n"
        "instruments:\n  scope: {type: oscilloscope, mock: true}\n"
    )
    station = get_station("bench")
    assert station is not None
    assert update_station_in_place(station.model_copy(update={"hostname": None}))
    assert "hostname" not in _own(project, "stations/bench.yaml")


def test_a_null_the_file_already_holds_survives_a_save(project: Path) -> None:
    station = get_station("bench")
    assert station is not None
    save_station(station.model_copy(update={"location": None}))
    again = get_station("bench")
    assert again is not None
    save_station(again)
    own = _own(project, "stations/bench.yaml")
    assert "location" in own and own["location"] is None


def test_a_key_inside_an_entry_the_file_holds_is_dropped_whole(project: Path) -> None:
    """An entry the file holds replaces the base's whole; a nested key is not nulled."""
    (project / "stations/bench.yaml").write_text(
        "name: Bench\nbase: family\ninstruments:\n"
        "  psu: {type: psu, mock: true, resource_name: ASRL1}\n"
    )
    station = get_station("bench")
    assert station is not None
    psu = station.instruments["psu"].model_copy(update={"resource_name": None})
    save_station(station.model_copy(update={"instruments": {**station.instruments, "psu": psu}}))
    entry = _own(project, "stations/bench.yaml")["instruments"]["psu"]
    assert "resource_name" not in entry


def test_a_save_with_a_missing_base_is_refused(project: Path) -> None:
    station = get_station("bench")
    assert station is not None
    with pytest.raises(ConfigError, match="not found"):
        save_station(station.model_copy(update={"base": "nowhere"}))


def test_a_removed_key_the_file_lacks_is_nulled_only_when_the_base_holds_it() -> None:
    """A key in the model but not in the file (a derived value) is written ``null`` only to
    cancel a base's value, never in a file with no ``base:`` or against a base without it."""
    current = {"name": "Bench", "derived": 1}
    new = {"name": "Bench"}
    no_base = CommentedMap({"name": "Bench"})
    _write_differences(no_base, current, new)
    assert "derived" not in no_base
    other_base = CommentedMap({"name": "Bench"})
    _write_differences(other_base, current, new, base={"other": 1})
    assert "derived" not in other_base
    held = CommentedMap({"name": "Bench"})
    _write_differences(held, current, new, base={"derived": 1})
    assert "derived" in held and held["derived"] is None
