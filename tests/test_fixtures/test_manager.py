"""Tests for FixtureManager and PinAccessor."""

import pytest

from testerkit.fixtures.manager import FixtureManager, PinAccessor
from testerkit.instruments.mocks import Mock
from testerkit.models.test_config import FixtureConnection, FixtureDefinition


class FakeDMM:
    """Fake DMM class for testing."""

    def __init__(self, resource: str = ""):
        self.resource = resource
        self._connected = False

    def connect(self):
        self._connected = True

    def disconnect(self):
        self._connected = False

    def measure_voltage(self):
        pass


class FakePSU:
    """Fake PSU class for testing."""

    def __init__(self, resource: str = ""):
        self.resource = resource
        self._connected = False

    def connect(self):
        self._connected = True

    def disconnect(self):
        self._connected = False

    def set_voltage(self, voltage: float):
        pass

    def enable_output(self):
        pass

    def disable_output(self):
        pass


class TestFixtureManager:
    """Tests for FixtureManager routing."""

    @pytest.fixture
    def fx_config(self):
        """Fixture providing a test fixture configuration."""
        return FixtureDefinition(
            id="test_fixture",
            parts=["test_part"],
            connections={
                "vout_measure": FixtureConnection(
                    name="vout_measure",
                    instrument_role="dmm_main",
                    instrument_channel="1",
                    uut_pin="VOUT",
                    net="VOUT_3V3",
                ),
                "vin_supply": FixtureConnection(
                    name="vin_supply",
                    instrument_role="psu_main",
                    instrument_channel="CH1",
                    uut_pin="VIN",
                    net="VIN_5V",
                ),
            },
        )

    @pytest.fixture
    def inst_map(self):
        """Fixture providing mock instruments."""
        dmm = Mock(FakeDMM, measure_voltage=3.3)
        psu = Mock(FakePSU)
        dmm.connect()
        psu.connect()
        yield {"dmm_main": dmm, "psu_main": psu}
        dmm.disconnect()
        psu.disconnect()

    def test_get_connection(self, fx_config, inst_map):
        manager = FixtureManager(fx_config, inst_map)
        conn = manager.get_connection("vout_measure")
        assert conn.name == "vout_measure"
        assert conn.instrument_role == "dmm_main"

    def test_get_connection_not_found(self, fx_config, inst_map):
        manager = FixtureManager(fx_config, inst_map)
        with pytest.raises(KeyError, match="nonexistent"):
            manager.get_connection("nonexistent")

    def test_get_connection_for_pin(self, fx_config, inst_map):
        manager = FixtureManager(fx_config, inst_map)
        conn = manager.get_connection_for_pin("VOUT")
        assert conn.name == "vout_measure"
        assert conn.uut_pin == "VOUT"

    def test_get_connection_for_net(self, fx_config, inst_map):
        manager = FixtureManager(fx_config, inst_map)
        conn = manager.get_connection_for_net("VIN_5V")
        assert conn.name == "vin_supply"
        assert conn.net == "VIN_5V"

    def test_get_instrument_for_connection(self, fx_config, inst_map):
        manager = FixtureManager(fx_config, inst_map)
        inst = manager.get_instrument_for_connection("vout_measure")
        assert isinstance(inst, FakeDMM)

    def test_get_instrument_for_pin(self, fx_config, inst_map):
        manager = FixtureManager(fx_config, inst_map)
        inst = manager.get_instrument_for_pin("VOUT")
        assert isinstance(inst, FakeDMM)

    def test_get_channel_for_connection(self, fx_config, inst_map):
        manager = FixtureManager(fx_config, inst_map)
        channel = manager.get_channel_for_connection("vout_measure")
        assert channel == "1"

    def test_list_pins(self, fx_config, inst_map):
        manager = FixtureManager(fx_config, inst_map)
        pins = manager.list_pins()
        assert "VOUT" in pins
        assert "VIN" in pins
        assert len(pins) == 2

    def test_list_connections(self, fx_config, inst_map):
        manager = FixtureManager(fx_config, inst_map)
        connections = manager.list_connections()
        assert "vout_measure" in connections
        assert "vin_supply" in connections


class TestPinAccessor:
    """Tests for PinAccessor dict-like interface."""

    @pytest.fixture
    def pin_accessor(self):
        """Fixture providing a PinAccessor with mock instruments."""
        fc = FixtureDefinition(
            id="test_fixture",
            parts=["test_part"],
            connections={
                "vout_measure": FixtureConnection(
                    name="vout_measure",
                    instrument_role="dmm_main",
                    uut_pin="VOUT",
                ),
                "vin_supply": FixtureConnection(
                    name="vin_supply",
                    instrument_role="psu_main",
                    uut_pin="VIN",
                ),
            },
        )
        dmm = Mock(FakeDMM, measure_voltage=3.3)
        psu = Mock(FakePSU)
        dmm.connect()
        psu.connect()
        inst_map = {"dmm_main": dmm, "psu_main": psu}
        manager = FixtureManager(fc, inst_map)
        yield PinAccessor(manager)
        dmm.disconnect()
        psu.disconnect()

    def test_getitem(self, pin_accessor):
        vout = pin_accessor["VOUT"]
        assert vout.name == "vout_measure"
        assert isinstance(vout.instrument, FakeDMM)

    def test_getitem_not_found(self, pin_accessor):
        with pytest.raises(KeyError):
            _ = pin_accessor["NONEXISTENT"]

    def test_contains(self, pin_accessor):
        assert "VOUT" in pin_accessor
        assert "VIN" in pin_accessor
        assert "NONEXISTENT" not in pin_accessor

    def test_keys(self, pin_accessor):
        keys = pin_accessor.keys()
        assert "VOUT" in keys
        assert "VIN" in keys

    def test_get_with_default(self, pin_accessor):
        vout = pin_accessor.get("VOUT")
        assert isinstance(vout.instrument, FakeDMM)

        default = pin_accessor.get("NONEXISTENT", "default")
        assert default == "default"

    def test_measure_via_accessor(self, pin_accessor):
        """Test the full UUT-centric flow."""
        voltage = pin_accessor["VOUT"].instrument.measure_voltage()
        assert float(voltage) == pytest.approx(3.3, abs=0.001)

    def test_supply_via_accessor(self, pin_accessor):
        """Test setting voltage via accessor."""
        psu = pin_accessor["VIN"]
        psu.instrument.set_voltage(5.0)
        psu.instrument.enable_output()
        # PSU is mock so just verify no exceptions
        psu.instrument.disable_output()
