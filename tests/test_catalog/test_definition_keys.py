"""Instrument definition keys (L5-1): `scaffold` gone, optional `datasheet`/`revision`,
canonical `type`, a role's `type` taken from its definition, `driver` optional."""

from __future__ import annotations

import shutil
import warnings
from pathlib import Path

import pytest

import testerkit
from testerkit.config_errors import ConfigError, ConfigWarning
from testerkit.store import load_catalog_entry, load_station

SHIPPED = Path(testerkit.__file__).parent / "instruments"
_DEFINITION = "manufacturer: Acme\nmodel: M1\ntype: {type}\n"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_scaffold_is_an_error_that_says_what_to_do(tmp_path):
    path = _write(
        tmp_path, "instruments/acme.yaml", _DEFINITION.format(type="dmm") + "scaffold: true\n"
    )
    with pytest.raises(ConfigError) as err:
        load_catalog_entry(path)
    text = str(err.value)
    assert "scaffold" in text
    assert "delete it; add `datasheet:` when the definition was checked against one" in text


def test_datasheet_and_revision_are_optional_keys(tmp_path):
    path = _write(
        tmp_path,
        "instruments/acme.yaml",
        _DEFINITION.format(type="dmm") + "datasheet: https://acme.test/m1.pdf\nrevision: B\n",
    )
    entry = load_catalog_entry(path)
    assert entry.datasheet == "https://acme.test/m1.pdf"
    assert entry.revision == "B"


def test_type_synonym_in_a_definition_warns_and_is_stored_canonical(tmp_path):
    path = _write(tmp_path, "instruments/acme.yaml", _DEFINITION.format(type="scope"))
    with pytest.warns(ConfigWarning, match="scope.*oscilloscope"):
        entry = load_catalog_entry(path)
    assert entry.type == "oscilloscope"


def test_canonical_type_does_not_warn(tmp_path):
    path = _write(tmp_path, "instruments/acme.yaml", _DEFINITION.format(type="dmm"))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert load_catalog_entry(path).type == "dmm"


def test_type_synonym_on_a_role_warns_and_is_stored_canonical(tmp_path):
    path = _write(
        tmp_path,
        "stations/bench.yaml",
        "instruments:\n  psu:\n    type: power_supply\n    mock: true\n",
    )
    with pytest.warns(ConfigWarning, match="power_supply.*psu"):
        station = load_station(path)
    assert station.instruments["psu"].type == "psu"


def test_role_without_type_takes_it_from_its_definition(tmp_path):
    _write(tmp_path, "instruments/acme.yaml", _DEFINITION.format(type="dmm"))
    path = _write(
        tmp_path,
        "stations/bench.yaml",
        "instruments:\n  dmm:\n    definition: acme\n    resource_name: ASRL1::INSTR\n",
    )
    assert load_station(path).instruments["dmm"].type == "dmm"


def test_role_type_is_kept_when_it_differs_from_the_definition(tmp_path):
    _write(tmp_path, "instruments/acme.yaml", _DEFINITION.format(type="dmm"))
    path = _write(
        tmp_path,
        "stations/bench.yaml",
        "instruments:\n  dmm:\n    type: smu\n    definition: acme\n    mock: true\n",
    )
    assert load_station(path).instruments["dmm"].type == "smu"


def test_role_with_no_type_and_no_definition_is_a_config_error(tmp_path):
    path = _write(tmp_path, "stations/bench.yaml", "instruments:\n  dmm:\n    mock: true\n")
    with pytest.raises(ConfigError) as err:
        load_station(path)
    assert "instruments.dmm.type" in str(err.value)
    assert "definition" in str(err.value)


def test_role_with_a_definition_that_does_not_exist_and_no_type_is_a_config_error(tmp_path):
    path = _write(
        tmp_path,
        "stations/bench.yaml",
        "instruments:\n  dmm:\n    definition: nope\n    mock: true\n",
    )
    with pytest.raises(ConfigError) as err:
        load_station(path)
    assert "instruments.dmm.definition" in str(err.value)
    assert "nope" in str(err.value)


def test_role_driver_may_come_from_the_definition(tmp_path):
    _write(
        tmp_path,
        "instruments/acme.yaml",
        _DEFINITION.format(type="dmm") + "driver: acme.drivers.M1\n",
    )
    path = _write(
        tmp_path,
        "stations/bench.yaml",
        "instruments:\n  dmm:\n    definition: acme\n    resource_name: ASRL1::INSTR\n",
    )
    assert load_station(path).instruments["dmm"].definition == "acme"


def test_real_role_with_nothing_to_find_the_instrument_by_is_still_an_error(tmp_path):
    path = _write(tmp_path, "stations/bench.yaml", "instruments:\n  dmm:\n    type: dmm\n")
    with pytest.raises(ConfigError) as err:
        load_station(path)
    assert "instruments.dmm" in str(err.value)


@pytest.mark.parametrize("template", sorted(p.stem for p in SHIPPED.glob("generic_*.yaml")))
def test_shipped_templates_load_without_a_warning_as_project_copies(tmp_path, template):
    target = tmp_path / "instruments" / f"{template}.yaml"
    target.parent.mkdir()
    shutil.copy(SHIPPED / f"{template}.yaml", target)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        load_catalog_entry(target)
