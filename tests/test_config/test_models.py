"""Tests for TesterKit configuration models."""

import pytest
from pydantic import ValidationError

from testerkit.models.capability import Capability, Condition, Control, RangeSpec, Signal
from testerkit.models.enums import Comparator, Direction, MeasurementFunction
from testerkit.models.station import (
    InstrumentConfig,
    StationDefinition,
    StationInstrumentConfig,
    StationType,
)
from testerkit.models.test_config import (
    FixtureConnection,
    FixtureDefinition,
    Limit,
    MeasurementLimitConfig,
    RetryConfig,
    SweepEntry,
)


class TestLimit:
    def test_limit_creation(self):
        limit = Limit(low=4.5, high=5.5, unit="V")
        assert limit.low == 4.5
        assert limit.high == 5.5
        assert limit.unit == "V"
        assert limit.nominal is None
        assert limit.spec_ref is None

    def test_limit_with_all_fields(self):
        limit = Limit(
            low=4.5,
            high=5.5,
            nominal=5.0,
            unit="V",
            spec_ref="PWR-RAIL-5V",
        )
        assert limit.nominal == 5.0
        assert limit.spec_ref == "PWR-RAIL-5V"

    def test_limit_nominal_only(self):
        limit = Limit(nominal=3.3, unit="V")
        assert limit.low is None
        assert limit.high is None
        assert limit.nominal == 3.3

    def test_one_sided_limits_load(self):
        assert Limit(high=5, comparator=Comparator.LT, unit="V").high == 5
        assert Limit(high=5, comparator=Comparator.LE, unit="V").high == 5
        assert Limit(low=5, comparator=Comparator.GT, unit="V").low == 5
        assert Limit(low=5, comparator=Comparator.GE, unit="V").low == 5
        assert Limit(low=1, high=2, comparator=Comparator.GTLT, unit="V").high == 2

    def test_from_row_one_sided_with_own_bound(self):
        limit = Limit.from_row(low=None, high=5.0, nominal=None, unit="V", comparator=Comparator.LT)
        assert limit is not None
        assert 4.0 in limit
        assert 6.0 not in limit

    def test_lt_with_low_is_error(self):
        with pytest.raises(ValidationError) as exc:
            Limit(low=5, comparator=Comparator.LT, unit="V")
        text = str(exc.value)
        assert "comparator LT uses only 'high'; 'low' is not allowed." in text
        assert "write {high: 5, comparator: LT}, or use GT/GE for a lower bound." in text

    def test_gt_with_high_is_error(self):
        with pytest.raises(ValidationError, match="comparator GT uses only 'low'"):
            Limit(high=5, comparator=Comparator.GT, unit="V")

    def test_one_sided_without_own_bound_is_error(self):
        with pytest.raises(ValidationError, match="comparator LE uses only 'high'"):
            Limit(nominal=1, comparator=Comparator.LE, unit="V")

    @pytest.mark.parametrize(
        ("key", "hint"),
        [
            ("min", "'min' is not a limit key. Did you mean 'low'?"),
            ("max", "'max' is not a limit key. Did you mean 'high'?"),
            (
                "above",
                "'above' is not a limit key. Did you mean {low: <value>, comparator: GT}?",
            ),
            (
                "below",
                "'below' is not a limit key. Did you mean {high: <value>, comparator: LT}?",
            ),
        ],
    )
    def test_wrong_keys_rejected_with_replacement(self, key, hint):
        with pytest.raises(ValidationError) as exc:
            Limit.model_validate({key: 1, "unit": "V"})
        assert hint in str(exc.value)


class TestMeasurementLimitConfig:
    def test_without_comparator_is_unchecked(self):
        assert MeasurementLimitConfig(low=1, high=2, unit="V").low == 1

    def test_one_sided_loads(self):
        assert MeasurementLimitConfig(high=5, comparator=Comparator.LT, unit="V").high == 5

    def test_wrong_side_is_error(self):
        with pytest.raises(ValidationError, match="comparator LT uses only 'high'"):
            MeasurementLimitConfig(low=5, comparator=Comparator.LT, unit="V")

    def test_wrong_keys_rejected(self):
        with pytest.raises(ValidationError, match="'min' is not a limit key. Did you mean 'low'"):
            MeasurementLimitConfig.model_validate({"min": 1, "unit": "V"})
        with pytest.raises(ValidationError, match="'below' is not a limit key"):
            MeasurementLimitConfig.model_validate({"below": 1})


class TestStationRoleKeys:
    def test_new_keys_load(self):
        role = StationInstrumentConfig.model_validate(
            {
                "type": "dmm",
                "definition": "generic_dmm",
                "resource_name": "TCPIP::1::INSTR",
                "serial_number": "SN1",
            }
        )
        assert role.definition == "generic_dmm"
        assert role.resource_name == "TCPIP::1::INSTR"
        assert role.serial_number == "SN1"

    @pytest.mark.parametrize(
        ("old", "value", "replacement"),
        [
            ("resource", "TCPIP::1::INSTR", "resource_name"),
            ("catalog_ref", "generic_dmm", "definition"),
            ("channels", {"1": "ch1"}, "fixture connection `instrument_channel`"),
            ("name", "dmm", "the key is the name"),
        ],
    )
    def test_old_role_key_errors_with_the_replacement(self, old, value, replacement):
        with pytest.raises(ValidationError, match=replacement) as info:
            StationInstrumentConfig.model_validate(
                {"type": "dmm", "mock": True, "driver": "x.Y", old: value}
            )
        assert f"`{old}` is no longer a key here" in str(info.value)

    def test_supported_phases_errors_with_the_replacement(self):
        with pytest.raises(ValidationError, match="profile `stations:` / fixture `stations:`"):
            StationDefinition.model_validate(
                {"id": "bench", "name": "Bench", "supported_phases": ["production"]}
            )


class TestInstrumentConfig:
    def test_instrument_config_minimal(self):
        config = InstrumentConfig(type="dmm", driver="pyvisa")
        assert config.type == "dmm"
        assert config.driver == "pyvisa"
        assert config.resource is None
        assert config.settings == {}

    def test_instrument_config_with_settings(self):
        config = InstrumentConfig(
            type="dmm",
            driver="pyvisa",
            resource="TCPIP::192.168.1.100::INSTR",
            settings={"nplc": 1, "auto_range": True},
        )
        assert config.resource == "TCPIP::192.168.1.100::INSTR"
        assert config.settings["nplc"] == 1


class TestStationType:
    def test_station_type(self):
        station_type = StationType(
            id="universal_bench",
            description="Universal test bench",
            instruments={
                "dmm": InstrumentConfig(type="dmm", driver="pyvisa"),
                "psu": InstrumentConfig(type="power_supply", driver="pyvisa"),
            },
            capabilities=["functional", "parametric"],
        )
        assert station_type.id == "universal_bench"
        assert "dmm" in station_type.instruments
        assert "psu" in station_type.instruments
        assert "functional" in station_type.capabilities


class TestFixtureConfig:
    def test_fixture_config(self):
        config = FixtureDefinition(
            id="part_a_fixture",
            part_family="part_a",
            connections={
                "vcc": FixtureConnection(name="VCC", instrument="psu", instrument_channel="CH1"),
                "gnd": FixtureConnection(
                    name="GND", instrument="psu", instrument_channel="CH1_GND"
                ),
            },
        )
        assert config.id == "part_a_fixture"
        assert "vcc" in config.connections
        assert config.connections["vcc"].instrument == "psu"


class TestRetryConfig:
    def test_retry_defaults(self):
        config = RetryConfig()
        assert config.max_retries == 0
        assert config.delay == 0
        assert config.on is None

    def test_retry_custom(self):
        config = RetryConfig(
            max_retries=2,
            delay=0.5,
            on=["TimeoutError", "ConnectionError"],
        )
        assert config.max_retries == 2
        assert config.delay == 0.5
        assert config.on == ["TimeoutError", "ConnectionError"]


class TestCapabilityDisjointNamespaces:
    """Capability must reject overlapping keys across signals/conditions/controls."""

    def _make(self, signals=None, conditions=None, controls=None):
        return Capability(
            function=MeasurementFunction.DC_VOLTAGE,
            direction=Direction.INPUT,
            signals=signals or {},
            conditions=conditions or {},
            controls=controls or {},
        )

    def test_disjoint_keys_ok(self):
        cap = self._make(
            signals={"voltage": Signal(range=RangeSpec(min=0, max=10, unit="V"))},
            conditions={"frequency": Condition(range=RangeSpec(min=1, max=1000, unit="Hz"))},
            controls={"coupling": Control(options=["AC", "DC"])},
        )
        assert cap.function == MeasurementFunction.DC_VOLTAGE

    def test_signals_conditions_overlap_rejected(self):
        with pytest.raises(ValueError, match="signals.*conditions"):
            self._make(
                signals={"frequency": Signal(range=RangeSpec(min=0, max=10, unit="Hz"))},
                conditions={"frequency": Condition(range=RangeSpec(min=1, max=1000, unit="Hz"))},
            )

    def test_signals_controls_overlap_rejected(self):
        with pytest.raises(ValueError, match="signals.*controls"):
            self._make(
                signals={"voltage": Signal(range=RangeSpec(min=0, max=10, unit="V"))},
                controls={"voltage": Control(range=RangeSpec(min=0, max=5, unit="V"))},
            )

    def test_conditions_controls_overlap_rejected(self):
        with pytest.raises(ValueError, match="conditions.*controls"):
            self._make(
                conditions={"frequency": Condition(range=RangeSpec(min=1, max=1000, unit="Hz"))},
                controls={"frequency": Control(options=["50", "60"])},
            )


class TestSweepEntry:
    def test_same_layer_length_mismatch_names_both_keys_and_lengths(self):
        with pytest.raises(ValueError) as exc:
            SweepEntry.model_validate({"vin": [3.3, 5.0], "vout": [1.0]})
        message = str(exc.value)
        assert "vin has 2" in message
        assert "vout has 1" in message
        assert "Put them in separate layers to multiply them." in message
