"""Tests for limit derivation from part specifications."""

import pytest

from testerkit.execution.limits import derive_limit
from testerkit.models.capability import AccuracySpec, PartBand, RangeSpec
from testerkit.models.enums import Comparator, Direction, MeasurementFunction
from testerkit.models.part import PartCharacteristic
from testerkit.models.test_config import Limit


class TestDeriveLimit:
    """Tests for derive_limit function."""

    @pytest.fixture
    def voltage_characteristic(self):
        """Create a voltage output characteristic with multiple conditions."""
        return PartCharacteristic(
            function=MeasurementFunction.DC_VOLTAGE,
            direction=Direction.OUTPUT,
            unit="V",
            pin="VOUT",
            datasheet_ref="DS-001 Section 7.3",
            bands=[
                PartBand(
                    when={
                        "temperature": RangeSpec(low=25, high=25),
                        "load": RangeSpec(low=0.1, high=0.1),
                    },
                    nominal=3.3,
                    accuracy=AccuracySpec(pct_reading=3.0),
                ),
                PartBand(
                    when={
                        "temperature": RangeSpec(low=25, high=25),
                        "load": RangeSpec(low=1.0, high=1.0),
                    },
                    nominal=3.3,
                    accuracy=AccuracySpec(pct_reading=5.0),
                ),
                PartBand(
                    when={
                        "temperature": RangeSpec(low=85, high=85),
                        "load": RangeSpec(low=1.0, high=1.0),
                    },
                    nominal=3.3,
                    accuracy=AccuracySpec(pct_reading=6.0),
                ),
            ],
        )

    def test_basic_limit_derivation(self, voltage_characteristic):
        """Test deriving a limit with no guardband."""
        limit = derive_limit(
            voltage_characteristic,
            conditions={"temperature": 25, "load": 0.1},
        )
        assert limit is not None

        assert isinstance(limit, Limit)
        assert limit.nominal == 3.3
        assert limit.unit == "V"
        # 3% of reading: 3.3 * 0.03 = 0.099
        assert limit.low == pytest.approx(3.201)
        assert limit.high == pytest.approx(3.399)
        assert limit.comparator == Comparator.GELE

    def test_limit_with_guardband(self, voltage_characteristic):
        """Test that guardband tightens the limits."""
        limit = derive_limit(
            voltage_characteristic,
            conditions={"temperature": 25, "load": 0.1},
            guardband_pct=10.0,
        )
        assert limit is not None

        # Spec range: 3.201 to 3.399 (0.198 total)
        # Guardband of 10% removes 0.0099 from each side
        expected_low = 3.201 + (0.198 * 0.10 / 2)
        expected_high = 3.399 - (0.198 * 0.10 / 2)
        assert limit.low == pytest.approx(expected_low)
        assert limit.high == pytest.approx(expected_high)

    def test_limit_different_conditions(self, voltage_characteristic):
        """Test deriving limit for different condition point."""
        limit = derive_limit(
            voltage_characteristic,
            conditions={"temperature": 85, "load": 1.0},
        )
        assert limit is not None

        # 6% pct_reading: uncertainty = 3.3 * 0.06 = 0.198
        assert limit.low == pytest.approx(3.3 - 0.198)
        assert limit.high == pytest.approx(3.3 + 0.198)

    def test_limit_no_matching_condition(self, voltage_characteristic):
        """Test that missing condition raises ValueError."""
        with pytest.raises(ValueError, match="has no spec band at temperature=-40, load=0.5"):
            derive_limit(
                voltage_characteristic,
                conditions={"temperature": -40, "load": 0.5},
            )

    def test_limit_with_explicit_limits(self):
        """Test deriving limit from explicit limit_low/high."""
        char = PartCharacteristic(
            function=MeasurementFunction.DC_VOLTAGE,
            direction=Direction.OUTPUT,
            unit="V",
            pin="VOUT",
            bands=[
                PartBand(
                    when={"temperature": RangeSpec(low=25, high=25)},
                    nominal=3.3,
                ),
            ],
        )

        limit = derive_limit(
            char,
            conditions={"temperature": 25},
            limit_low=3.0,
            limit_high=3.6,
        )
        assert limit is not None

        assert limit.low == 3.0
        assert limit.high == 3.6
        assert limit.nominal == 3.3

    def test_limit_le_comparator(self):
        """Test LE comparator with explicit limit."""
        char = PartCharacteristic(
            function=MeasurementFunction.DC_CURRENT,
            direction=Direction.INPUT,
            unit="A",
            pin="VIN",
            bands=[
                PartBand(
                    when={"temperature": RangeSpec(low=25, high=25)},
                    nominal=0.010,
                ),
            ],
        )

        limit = derive_limit(
            char,
            conditions={"temperature": 25},
            comparator=Comparator.LE,
            limit_high=0.015,
        )
        assert limit is not None

        assert limit.comparator == Comparator.LE
        assert limit.high == 0.015
        assert limit.low is None

    def test_limit_spec_ref_traceability(self, voltage_characteristic):
        """Test that spec_ref includes condition info for traceability."""
        limit = derive_limit(
            voltage_characteristic,
            conditions={"temperature": 25, "load": 0.1},
        )
        assert limit is not None

        assert limit.spec_ref is not None
        assert "DS-001 Section 7.3" in limit.spec_ref
        assert "temperature=25" in limit.spec_ref
        assert "load=0.1" in limit.spec_ref

    def test_limit_spec_id_from_char_id_param(self, voltage_characteristic):
        """Test that characteristic is set from explicit char_id parameter."""
        limit = derive_limit(
            voltage_characteristic,
            conditions={"temperature": 25, "load": 0.1},
            char_id="output_voltage",
        )
        assert limit is not None

        assert limit.characteristic == "output_voltage"

    def test_limit_spec_id_none_without_char_id(self, voltage_characteristic):
        """Test that characteristic is None when no char_id provided."""
        limit = derive_limit(
            voltage_characteristic,
            conditions={"temperature": 25, "load": 0.1},
        )
        assert limit is not None

        assert limit.characteristic is None

    def test_guardband_le_comparator(self):
        """Test guardband with single-sided LE comparator."""
        char = PartCharacteristic(
            function=MeasurementFunction.DC_CURRENT,
            direction=Direction.INPUT,
            unit="A",
            pin="VIN",
            bands=[
                PartBand(
                    when={"temperature": RangeSpec(low=25, high=25)},
                    nominal=0.5,
                ),
            ],
        )

        limit = derive_limit(
            char,
            conditions={"temperature": 25},
            comparator=Comparator.LE,
            limit_high=1.0,
            guardband_pct=10.0,
        )
        assert limit is not None

        # LE with 10% guardband: 1.0 - 0.1 = 0.9
        assert limit.high == 0.9
        assert limit.comparator == Comparator.LE

    def test_guardband_ge_comparator(self):
        """Test guardband with single-sided GE comparator."""
        char = PartCharacteristic(
            function=MeasurementFunction.DC_VOLTAGE,
            direction=Direction.OUTPUT,
            unit="V",
            pin="VOUT",
            bands=[
                PartBand(
                    when={"temperature": RangeSpec(low=25, high=25)},
                    nominal=5.0,
                ),
            ],
        )

        limit = derive_limit(
            char,
            conditions={"temperature": 25},
            comparator=Comparator.GE,
            limit_low=3.0,
            guardband_pct=10.0,
        )
        assert limit is not None

        # GE with 10% guardband: 3.0 + 0.3 = 3.3
        assert limit.low == 3.3
        assert limit.comparator == Comparator.GE

    @pytest.mark.parametrize("comparator", [Comparator.EQ, Comparator.NE])
    def test_eq_on_a_nominal_alone_is_refused(self, comparator):
        """A nominal alone cannot judge, so asking with EQ or NE is an error (Y230)."""
        char = PartCharacteristic(
            function=MeasurementFunction.DC_VOLTAGE,
            direction=Direction.OUTPUT,
            unit="V",
            pin="VOUT",
            bands=[
                PartBand(
                    when={"temperature": RangeSpec(low=25, high=25)},
                    nominal=3.3,
                ),
            ],
        )

        with pytest.raises(ValueError, match="states only `nominal`"):
            derive_limit(
                char,
                conditions={"temperature": 25},
                comparator=comparator,
                guardband_pct=10.0,
            )


class TestGuardbandEdgeCases:
    """Tests for guardband edge cases."""

    def test_zero_guardband(self):
        """Test that zero guardband returns original limits."""
        char = PartCharacteristic(
            function=MeasurementFunction.DC_VOLTAGE,
            direction=Direction.OUTPUT,
            unit="V",
            pin="VOUT",
            bands=[
                PartBand(
                    when={"temperature": RangeSpec(low=25, high=25)},
                    nominal=3.3,
                ),
            ],
        )

        limit = derive_limit(
            char,
            conditions={"temperature": 25},
            limit_low=3.0,
            limit_high=3.6,
        )
        assert limit is not None

        assert limit.low == 3.0
        assert limit.high == 3.6

    def test_large_guardband(self):
        """Test that large guardband significantly tightens limits."""
        char = PartCharacteristic(
            function=MeasurementFunction.DC_VOLTAGE,
            direction=Direction.OUTPUT,
            unit="V",
            pin="VOUT",
            bands=[
                PartBand(
                    when={"temperature": RangeSpec(low=25, high=25)},
                    nominal=3.5,
                ),
            ],
        )

        limit = derive_limit(
            char,
            conditions={"temperature": 25},
            limit_low=3.0,
            limit_high=4.0,
            guardband_pct=50.0,
        )
        assert limit is not None

        # Original range: 1.0, guardband removes 0.25 from each side
        assert limit.low == 3.25
        assert limit.high == 3.75
