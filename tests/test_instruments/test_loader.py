"""Tests for instrument and station configuration loader."""

from datetime import date

from testerkit.instruments.loader import resolve_station_instruments
from testerkit.models.instrument import CalibrationInfo, InstrumentInfo


class TestInstrumentInfo:
    """Tests for InstrumentInfo Pydantic model."""

    def test_empty(self):
        """Empty model is falsy."""
        info = InstrumentInfo()
        assert not info

    def test_full_info(self):
        """model_validate all fields."""
        data = {
            "manufacturer": "Keithley",
            "model": "2400",
            "serial": "ABC123",
            "firmware": "A02",
        }
        info = InstrumentInfo.model_validate(data)
        assert info.manufacturer == "Keithley"
        assert info.model == "2400"
        assert info.serial == "ABC123"
        assert info.firmware == "A02"

    def test_numeric_fields_coerced(self):
        """Numeric model/serial coerced to string by Pydantic."""
        data = {"model": 2400, "serial": 12345}
        info = InstrumentInfo.model_validate(data)
        assert info.model == "2400"
        assert info.serial == "12345"


class TestCalibrationInfo:
    """Tests for CalibrationInfo Pydantic model."""

    def test_empty(self):
        """Empty model is falsy."""
        cal = CalibrationInfo()
        assert not cal

    def test_full_calibration(self):
        """model_validate all fields."""
        data = {
            "due_date": "2025-06-15",
            "last_cal": "2024-06-15",
            "certificate": "CAL-2024-001",
            "lab": "Acme Calibration",
        }
        cal = CalibrationInfo.model_validate(data)
        assert cal.due_date == date(2025, 6, 15)
        assert cal.last_cal == date(2024, 6, 15)
        assert cal.certificate == "CAL-2024-001"
        assert cal.lab == "Acme Calibration"

    def test_date_object_preserved(self):
        """Date objects passed through."""
        cal = CalibrationInfo.model_validate({"due_date": date(2025, 6, 15)})
        assert cal.due_date == date(2025, 6, 15)


class TestResolveStationInstruments:
    """Tests for resolve_station_instruments."""

    def test_resolves_station_roles(self):
        """Each role becomes a record carrying its resource name and driver."""
        from testerkit.models.station import StationDefinition, StationInstrumentConfig

        station_config = StationDefinition(
            id="test_station",
            name="Test Station",
            instruments={
                "dmm": StationInstrumentConfig(
                    type="dmm",
                    driver="pymeasure.instruments.keithley.Keithley2000",
                    resource_name="GPIB::16::INSTR",
                ),
            },
        )

        records = resolve_station_instruments(station_config)

        assert len(records) == 1
        dmm = records["dmm"]
        assert dmm.role == "dmm"
        assert dmm.resource_name == "GPIB::16::INSTR"
        assert dmm.driver == "pymeasure.instruments.keithley.Keithley2000"

    def test_multiple_instruments(self, tmp_path):
        """Multiple instruments in one station."""
        from testerkit.models.station import StationDefinition, StationInstrumentConfig

        station_config = StationDefinition(
            id="test_station",
            name="Test Station",
            instruments={
                "dmm": StationInstrumentConfig(
                    type="dmm",
                    driver="mydriver.DMM",
                    resource_name="GPIB::16::INSTR",
                ),
                "psu": StationInstrumentConfig(
                    type="psu",
                    driver="mydriver.PSU",
                    resource_name="GPIB::17::INSTR",
                ),
            },
        )

        records = resolve_station_instruments(station_config)

        assert len(records) == 2
        assert records["dmm"].resource_name == "GPIB::16::INSTR"
        assert records["psu"].resource_name == "GPIB::17::INSTR"
