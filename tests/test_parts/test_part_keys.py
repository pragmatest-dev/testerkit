"""Part keys: pin `designator` / `type`, `part_number` default, no `name:` in entries."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.models.part import PinRole
from testerkit.store import load_part
from testerkit.ui.shared.services import discover_parts, save_part

_CHARACTERISTIC = """\
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
"""


def _write(tmp_path: Path, name: str, text: str) -> Path:
    parts = tmp_path / "parts"
    parts.mkdir(exist_ok=True)
    path = parts / f"{name}.yaml"
    path.write_text(text)
    return path


def test_pin_reads_designator_and_type(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "board",
        "name: Board\npins:\n  GND:\n    designator: J1.2\n    type: ground\n" + _CHARACTERISTIC,
    )

    pin = load_part(path).pins["GND"]

    assert pin.designator == "J1.2"
    assert pin.type is PinRole.GROUND


def test_pin_name_key_errors_with_designator(tmp_path: Path) -> None:
    path = _write(
        tmp_path, "board", "name: Board\npins:\n  GND:\n    name: J1.2\n" + _CHARACTERISTIC
    )

    with pytest.raises(ConfigError) as exc:
        load_part(path)

    assert "`name` is no longer a key" in str(exc.value)
    assert "designator" in str(exc.value)


def test_pin_role_key_errors_with_type(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "board",
        "name: Board\npins:\n  GND:\n    designator: J1.2\n    role: ground\n" + _CHARACTERISTIC,
    )

    with pytest.raises(ConfigError) as exc:
        load_part(path)

    assert "`role` is no longer a key" in str(exc.value)
    assert "`type`" in str(exc.value)


def test_part_number_defaults_to_the_file_name(tmp_path: Path) -> None:
    path = _write(tmp_path, "buck_3v3", "name: Buck\n")

    assert load_part(path).part_number == "buck_3v3"


def test_part_number_in_the_file_is_kept(tmp_path: Path) -> None:
    path = _write(tmp_path, "buck_3v3", "name: Buck\npart_number: BK-3V3\n")

    assert load_part(path).part_number == "BK-3V3"


def test_name_inside_a_characteristic_entry_is_a_load_error(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        "board",
        "name: Board\npins:\n  VOUT:\n    designator: J1.1\n"
        + _CHARACTERISTIC
        + "    name: vout\n",
    )

    with pytest.raises(ConfigError) as exc:
        load_part(path)

    assert "name" in str(exc.value)


def test_parts_page_rows_carry_designator_and_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _write(
        tmp_path,
        "board",
        "name: Board\npins:\n  GND:\n    designator: J1.2\n    type: ground\n    net: GND\n"
        + _CHARACTERISTIC.replace("pin: VOUT", "pin: GND"),
    )

    (row,) = discover_parts()

    assert row["pins"] == [
        {"name": "GND", "designator": "J1.2", "type": "ground", "net": "GND", "description": ""}
    ]


def test_saving_the_parts_page_data_keeps_pins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _write(
        tmp_path,
        "board",
        "name: Board\npins:\n  GND:\n    designator: J1.2\n    type: ground\n    net: GND\n"
        + _CHARACTERISTIC.replace("pin: VOUT", "pin: GND"),
    )
    (row,) = discover_parts()

    save_part("board", {"name": "Board", "pins": row["pins"]})

    pin = load_part(tmp_path / "parts" / "board.yaml").pins["GND"]
    assert (pin.designator, pin.type, pin.net) == ("J1.2", PinRole.GROUND, "GND")
