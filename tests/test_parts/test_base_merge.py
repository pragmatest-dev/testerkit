"""Part ``base:`` follows the one merge rule (Y78).

A keyed map (``pins``, ``signal_groups``, ``characteristics``) merges by entry name:
a restated name replaces that entry whole, a new name adds, ``name: null`` removes.
Everything else the variant states replaces the base's value; the rest is inherited.
"""

from pathlib import Path
from textwrap import dedent

import pytest

from testerkit.config_errors import ConfigError
from testerkit.store import load_part

_BASE = dedent(
    """\
    name: Base Part
    revision: A
    part_number: BASE-1
    characteristics:
      out_a:
        function: dc_voltage
        direction: output
        unit: V
        pin: VOUT
        bands:
        - nominal: 3.3
          accuracy:
            pct_reading: 5.0
      out_b:
        function: dc_voltage
        direction: output
        unit: V
        pin: VOUT
        bands:
        - nominal: 5.0
          accuracy:
            pct_reading: 5.0
    pins:
      VOUT:
        designator: J1.1
        net: VOUT_NET
      GND:
        designator: J1.2
        net: GND
    """
)

_VARIANT = dedent(
    """\
    base: base_part
    revision: B
    characteristics:
      out_a:
        function: dc_voltage
        direction: output
        unit: V
        pin: VOUT
        bands:
        - nominal: 3.3
          accuracy:
            pct_reading: 2.0
    """
)


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / f"{name}.yaml"
    path.write_text(text)
    return path


class TestPartBaseMerge:
    def test_a_variant_that_restates_one_characteristic_keeps_the_others(self, tmp_path):
        _write(tmp_path, "base_part", _BASE)
        variant = _write(tmp_path, "variant_part", _VARIANT)

        part = load_part(variant, parts_dir=tmp_path)

        assert set(part.characteristics) == {"out_a", "out_b"}
        band = part.characteristics["out_a"].bands[0]
        assert band.accuracy is not None
        assert band.accuracy.pct_reading == 2.0

    def test_unrestated_sections_and_scalars_inherit_from_base(self, tmp_path):
        _write(tmp_path, "base_part", _BASE)
        variant = _write(tmp_path, "variant_part", _VARIANT)

        part = load_part(variant, parts_dir=tmp_path)

        assert set(part.pins) == {"VOUT", "GND"}
        assert part.part_number == "BASE-1"
        assert part.name == "Base Part"
        assert part.revision == "B"

    def test_variant_without_characteristics_inherits_all_base_entries(self, tmp_path):
        _write(tmp_path, "base_part", _BASE)
        variant = _write(tmp_path, "variant_part", "base: base_part\nrevision: B\n")

        part = load_part(variant, parts_dir=tmp_path)

        assert set(part.characteristics) == {"out_a", "out_b"}

    def test_a_restated_entry_replaces_the_inherited_entry_whole(self, tmp_path):
        _write(tmp_path, "base_part", _BASE)
        variant = _write(tmp_path, "variant_part", _VARIANT)

        part = load_part(variant, parts_dir=tmp_path)

        # The base's out_a had a 5.0 band; the variant's entry replaces it, not merges.
        assert [b.nominal for b in part.characteristics["out_a"].bands] == [3.3]

    def test_a_new_pin_name_adds_to_the_inherited_pins(self, tmp_path):
        _write(tmp_path, "base_part", _BASE)
        variant = _write(
            tmp_path,
            "variant_part",
            "base: base_part\npins:\n  TP:\n    designator: TP1\n",
        )

        part = load_part(variant, parts_dir=tmp_path)

        assert set(part.pins) == {"VOUT", "GND", "TP"}

    def test_null_removes_an_inherited_characteristic(self, tmp_path):
        _write(tmp_path, "base_part", _BASE)
        variant = _write(
            tmp_path, "variant_part", "base: base_part\ncharacteristics:\n  out_b: null\n"
        )

        part = load_part(variant, parts_dir=tmp_path)

        assert set(part.characteristics) == {"out_a"}

    def test_removing_a_name_the_base_lacks_is_an_error(self, tmp_path):
        _write(tmp_path, "base_part", _BASE)
        variant = _write(
            tmp_path, "variant_part", "base: base_part\ncharacteristics:\n  nope: null\n"
        )

        with pytest.raises(ConfigError, match="nope"):
            load_part(variant, parts_dir=tmp_path)
