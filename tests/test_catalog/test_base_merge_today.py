"""Characterize today's instrument-catalog ``base:`` merge (pins current behavior, card G-6).

Capabilities merge by ``(function, direction)``; inside a matching capability,
signals/conditions/controls/attributes merge parameter by parameter.
"""

from pathlib import Path
from textwrap import dedent

from testerkit.models.enums import Direction, MeasurementFunction
from testerkit.store import load_catalog_entry

_BASE = dedent(
    """\
    id: base_dmm
    manufacturer: Acme
    model: BASE
    type: dmm
    capabilities:
    - function: dc_voltage
      direction: input
      signals:
        voltage:
          range:
            min: 0.001
            max: 100
            unit: V
      attributes:
        bandwidth:
          range:
            min: 3
            max: 1000
            unit: Hz
    - function: dc_current
      direction: input
      signals:
        current:
          range:
            min: 0.000001
            max: 1
            unit: A
    """
)

_VARIANT = dedent(
    """\
    id: variant_dmm
    base: base_dmm
    manufacturer: Acme
    model: VARIANT
    type: dmm
    capabilities:
    - function: dc_voltage
      direction: input
      signals:
        voltage:
          range:
            min: 0.001
            max: 1000
            unit: V
    - function: resistance
      direction: input
      signals:
        resistance:
          range:
            min: 0.01
            max: 1000000
            unit: Ohm
    """
)


def _cap(entry, function, direction=Direction.INPUT):
    matches = [c for c in entry.capabilities if c.function == function and c.direction == direction]
    assert len(matches) == 1
    return matches[0]


class TestCatalogBaseMergeToday:
    def test_capabilities_merge_field_by_field(self, tmp_path: Path):
        (tmp_path / "base_dmm.yaml").write_text(_BASE)
        variant = tmp_path / "variant_dmm.yaml"
        variant.write_text(_VARIANT)

        entry = load_catalog_entry(variant)

        dc_v = _cap(entry, MeasurementFunction.DC_VOLTAGE)
        # Variant restated only ``signals.voltage``: that parameter is replaced...
        voltage_range = dc_v.signals["voltage"].range
        assert voltage_range is not None
        assert voltage_range.max == 1000
        # ...while the base's untouched ``attributes.bandwidth`` is kept.
        assert "bandwidth" in dc_v.attributes
        bandwidth_range = dc_v.attributes["bandwidth"].range
        assert bandwidth_range is not None
        assert bandwidth_range.max == 1000

    def test_base_only_and_variant_only_capabilities_both_present(self, tmp_path: Path):
        (tmp_path / "base_dmm.yaml").write_text(_BASE)
        variant = tmp_path / "variant_dmm.yaml"
        variant.write_text(_VARIANT)

        entry = load_catalog_entry(variant)

        current_range = _cap(entry, MeasurementFunction.DC_CURRENT).signals["current"].range
        resistance_range = _cap(entry, MeasurementFunction.RESISTANCE).signals["resistance"].range
        assert current_range is not None and resistance_range is not None
        assert current_range.max == 1
        assert resistance_range.max == (1000000)
        assert len(entry.capabilities) == 3

    def test_variant_new_signal_name_adds_to_matching_capability(self, tmp_path: Path):
        (tmp_path / "base_dmm.yaml").write_text(_BASE)
        variant = tmp_path / "variant_dmm.yaml"
        variant.write_text(
            dedent(
                """\
                id: variant_dmm
                base: base_dmm
                manufacturer: Acme
                model: VARIANT
                type: dmm
                capabilities:
                - function: dc_voltage
                  direction: input
                  signals:
                    ripple:
                      range:
                        min: 0
                        max: 1
                        unit: V
                """
            )
        )

        entry = load_catalog_entry(variant)

        dc_v = _cap(entry, MeasurementFunction.DC_VOLTAGE)
        assert set(dc_v.signals) == {"voltage", "ripple"}
