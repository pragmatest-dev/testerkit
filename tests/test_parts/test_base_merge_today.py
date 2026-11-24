"""Characterize today's part ``base:`` merge (pins current behavior, card G-6).

A variant that restates a section (``characteristics:``, ``pins:``) replaces the
base section whole; base entries the variant does not restate are dropped.
"""

from pathlib import Path
from textwrap import dedent

from testerkit.store import load_part

_BASE = dedent(
    """\
    id: base_part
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
        - value: 3.3
          accuracy:
            pct_reading: 5.0
      out_b:
        function: dc_voltage
        direction: output
        unit: V
        pin: VOUT
        bands:
        - value: 5.0
          accuracy:
            pct_reading: 5.0
    pins:
      VOUT:
        name: J1.1
        net: VOUT_NET
      GND:
        name: J1.2
        net: GND
    """
)

_VARIANT = dedent(
    """\
    id: variant_part
    base: base_part
    revision: B
    characteristics:
      out_a:
        function: dc_voltage
        direction: output
        unit: V
        pin: VOUT
        bands:
        - value: 3.3
          accuracy:
            pct_reading: 2.0
    """
)


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / f"{name}.yaml"
    path.write_text(text)
    return path


class TestPartBaseMergeToday:
    def test_restated_characteristics_drop_unrestated_base_entries(self, tmp_path):
        _write(tmp_path, "base_part", _BASE)
        variant = _write(tmp_path, "variant_part", _VARIANT)

        part = load_part(variant, parts_dir=tmp_path)

        # The variant's characteristics section replaces the base's whole.
        assert set(part.characteristics) == {"out_a"}
        assert "out_b" not in part.characteristics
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
        variant = _write(
            tmp_path, "variant_part", "id: variant_part\nbase: base_part\nrevision: B\n"
        )

        part = load_part(variant, parts_dir=tmp_path)

        assert set(part.characteristics) == {"out_a", "out_b"}
