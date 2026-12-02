"""The instrument-definition ``base:`` merge follows the one rule (Y78, Y171).

``channels`` and ``attributes`` merge by name; every other key the variant states
(``capabilities`` included, a list) replaces the base's whole; unstated keys are inherited.
A ``base:`` resolves only inside the project's ``instruments/`` folder.
"""

from pathlib import Path
from textwrap import dedent

import pytest

from testerkit.config_errors import ConfigError
from testerkit.models.enums import MeasurementFunction
from testerkit.store import load_catalog_entry

_BASE = dedent(
    """\
    manufacturer: Acme
    model: BASE
    type: dmm
    driver: acme.drivers.Base
    channels:
      "1":
        terminals: [hi, lo]
        connector: binding_post
      "2":
        terminals: [hi, lo]
        connector: binding_post
    attributes:
      bandwidth:
        range: {low: 3, high: 1000, unit: Hz}
    capabilities:
    - function: dc_voltage
      direction: input
      signals:
        voltage:
          range: {low: 0.001, high: 100, unit: V}
    - function: dc_current
      direction: input
      signals:
        current:
          range: {low: 0.000001, high: 1, unit: A}
    """
)


def _variant(tmp_path: Path, text: str) -> Path:
    (tmp_path / "base_dmm.yaml").write_text(_BASE)
    path = tmp_path / "variant_dmm.yaml"
    path.write_text("base: base_dmm\n" + dedent(text))
    return path


def test_unstated_keys_are_inherited_and_stated_scalars_replace(tmp_path: Path):
    entry = load_catalog_entry(_variant(tmp_path, "model: VARIANT\n"))

    assert entry.model == "VARIANT"
    assert entry.manufacturer == "Acme"
    assert entry.type == "dmm"
    assert entry.driver == "acme.drivers.Base"


def test_capabilities_replace_the_base_list_whole(tmp_path: Path):
    entry = load_catalog_entry(
        _variant(
            tmp_path,
            """\
            capabilities:
            - function: dc_voltage
              direction: input
              signals:
                voltage:
                  range: {low: 0.001, high: 1000, unit: V}
            """,
        )
    )

    assert [c.function for c in entry.capabilities] == [MeasurementFunction.DC_VOLTAGE]
    voltage_range = entry.capabilities[0].signals["voltage"].range
    assert voltage_range is not None and voltage_range.high == 1000


def test_capabilities_are_inherited_when_the_variant_states_none(tmp_path: Path):
    entry = load_catalog_entry(_variant(tmp_path, "model: V\n"))

    assert len(entry.capabilities) == 2


def test_channels_merge_by_name_and_null_removes(tmp_path: Path):
    entry = load_catalog_entry(
        _variant(
            tmp_path,
            """\
            channels:
              "2": null
              "3":
                terminals: [hi, lo]
                connector: bnc
            """,
        )
    )

    assert list(entry.channels) == ["1", "3"]


def test_attributes_merge_by_name(tmp_path: Path):
    entry = load_catalog_entry(
        _variant(
            tmp_path,
            """\
            attributes:
              ripple:
                range: {low: 0, high: 1, unit: V}
            """,
        )
    )

    assert set(entry.attributes) == {"bandwidth", "ripple"}


def test_removing_a_channel_the_base_lacks_is_an_error(tmp_path: Path):
    with pytest.raises(ConfigError) as err:
        load_catalog_entry(_variant(tmp_path, 'channels:\n  "9": null\n'))

    assert "channels.9" in str(err.value)


def test_base_resolves_only_inside_the_project(tmp_path: Path):
    (tmp_path / "instruments").mkdir()
    variant = tmp_path / "instruments" / "bench_dmm.yaml"
    variant.write_text("base: generic_dmm\nmodel: Bench DMM\n")

    with pytest.raises(ConfigError) as err:
        load_catalog_entry(variant)

    assert "generic_dmm" in str(err.value)


def test_a_base_only_variant_is_a_definition(tmp_path: Path):
    entry = load_catalog_entry(_variant(tmp_path, ""))

    assert entry.id == "variant_dmm"
    assert entry.model == "BASE"
    assert len(entry.capabilities) == 2
