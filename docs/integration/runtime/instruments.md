# Instrument Integration

TesterKit does NOT provide instrument drivers. You bring your own:
- **PyMeasure** (100+ drivers): https://pymeasure.readthedocs.io/
- **PyVISA** for raw SCPI: https://pyvisa.readthedocs.io/
- **Vendor libraries** (NI-DAQmx, etc.)

TesterKit provides utilities for discovery, identification, mocking, and traceability.

## Quick Start with PyVISA

Install PyVISA with the pure-Python backend (no NI-VISA or Keysight IO Libraries required):

```bash
pip install pyvisa pyvisa-py
```

### Direct PyVISA Usage

```python
import pyvisa

# Connect to instrument
rm = pyvisa.ResourceManager('@py')  # Use pyvisa-py backend
dmm = rm.open_resource("TCPIP::192.168.1.100::INSTR")

# Query identity
print(dmm.query("*IDN?"))

# Measure voltage
voltage = float(dmm.query("MEAS:VOLT:DC?"))
print(f"Voltage: {voltage} V")

dmm.close()
```

### With Station Config

For raw PyVISA (no driver class on the role or on its `definition:`), supply only `resource_name:` in your station YAML. TesterKit opens the
resource via `rm.open_resource(resource_name)`:

```yaml
# stations/bench_1.yaml
name: "Test Bench 1"

instruments:
  dmm:
    type: dmm
    resource_name: "TCPIP::192.168.1.100::INSTR"
    # no driver: here or in a definition — TesterKit opens via rm.open_resource(resource_name)
```

The `driver:` field is for a custom driver class that takes a resource string as its only argument.
`pyvisa.resources.MessageBasedResource` is not user-instantiable — omit `driver:` for raw PyVISA
and let the loader open it directly.

The pytest plugin constructs the driver and exposes it as a fixture:

```python
def test_voltage(dmm, measure):
    # dmm is a pyvisa MessageBasedResource opened by rm.open_resource()
    voltage = float(dmm.query("MEAS:VOLT:DC?"))
    measure("voltage", voltage)
```

## Using PyMeasure Drivers

PyMeasure provides high-level drivers for 100+ instruments. PyMeasure drivers take a resource
string as their first argument, which matches TesterKit's calling convention exactly:

```bash
pip install pymeasure
```

```yaml
# stations/bench_1.yaml
name: "Test Bench 1"

instruments:
  dmm:
    type: dmm
    driver: pymeasure.instruments.agilent.Agilent34410A
    resource_name: "TCPIP::192.168.1.100::INSTR"

  psu:
    type: psu
    driver: pymeasure.instruments.keysight.KeysightE36312A
    resource_name: "TCPIP::192.168.1.101::INSTR"
```

```python
def test_output_voltage(psu, dmm, measure):
    # Each output of this supply is a channel: ch_1, ch_2, ch_3
    psu.ch_1.current_limit = 0.5
    psu.ch_1.voltage_setpoint = 5.0
    try:
        psu.ch_1.output_enabled = True
        measure("output_voltage", dmm.voltage_dc)
    finally:
        psu.ch_1.output_enabled = False    # runs even when the test fails
```

> **Check every property name against the driver class.** PyMeasure does not reject a name it does not know when you set it. `psu.output_enabled = False` on this supply, without `ch_1`, sends nothing and gives no error, so the output stays on.

These names are from PyMeasure 0.16.0. Each class has its own, so look up yours in the PyMeasure documentation. PyMeasure describes `Agilent34410A` as the driver for the 34410A "and related multimeters" and has no class for the 34461A; if your meter is not a 34410A, check its readings before you rely on them.

TesterKit cannot read the model or serial number through these two classes. A run with a declared `definition:` or `serial_number:` warns that it could not verify them, so check yourself that the right instrument is at the address.

**Driver instantiation rule:** When `driver:` is set, TesterKit calls `driver_class(resource_name)` with
the resource string as the only argument. Any class that accepts a resource string first arg works
(PyMeasure, custom `VisaInstrument` subclasses, any SCPI wrapper with that convention). With
no `driver:` on the role or its `definition:`, supply `resource_name:` alone for raw PyVISA.

## Mock Instruments

For testing without hardware, TesterKit provides a `Mock` factory that works with any class:

```python
from pymeasure.instruments.keithley import Keithley2400
from testerkit import Mock

# Create mock that passes isinstance checks
smu = Mock(Keithley2400, voltage=5.0, current=1.5e-6)

assert isinstance(smu, Keithley2400)
assert smu.voltage == 5.0
```

Set `mock: true` on the instrument in station YAML and list method return values under
`mock_config:`; run with `--mock-instruments` to force mock mode for every instrument:

```yaml
# stations/bench_1.yaml
instruments:
  dmm:
    type: dmm
    driver: my_pkg.MyDMM
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock: true
    mock_config:
      measure_dc_voltage: 3.31
      measure_dc_current: 0.1
```

For the full `Mock(...)` value types (scalar / dict / callable), `simulate=True`, and
conftest-tier mocking, see [Custom drivers — Running without hardware](../../how-to/configuration/custom-drivers.md).

## Discovery

Scan for available VISA instruments:

```python
from testerkit.instruments.discovery import discover_visa, get_info_visa

# Find all instruments
resources = discover_visa()
# ["TCPIP::192.168.1.100::INSTR", "USB0::0x1234::0x5678::SN123::INSTR"]

# Get identity info
info = get_info_visa("TCPIP::192.168.1.100::INSTR")
# InstrumentInfo(manufacturer="Keysight", model="34461A", serial="SN123")
```

Or use the CLI:
```bash
testerkit discover
testerkit discover --json     # each instrument: "resource_name" and "identity"
```

`testerkit station setup` runs the same scan and writes the station; see [Configuring stations](../../how-to/configuration/configuring-stations.md#write-the-station-from-the-bench).

### Writing a discovery plugin

The built-in plugins scan VISA, NI, serial and LXI. To scan another bus, write a plugin and register it as an entry point:

```python
# my_package/discovery.py
from testerkit.instruments.discovery import InstrumentDiscovery
from testerkit.models.instrument import InstrumentInfo


class SrsDiscovery(InstrumentDiscovery):
    name = "srs"

    def discover(self) -> list[str]:
        """Scan for resources. Slow; runs at setup time only."""
        return ["ASRL/dev/ttyUSB3::INSTR"]

    def get_info(self, resource_name: str) -> InstrumentInfo | None:
        """Identify one resource. Fast; None when it does not answer."""
        return InstrumentInfo(manufacturer="SRS", model="SR830", serial="s/n 20113")
```

```toml
# pyproject.toml
[project.entry-points."testerkit.discovery"]
srs = "my_package.discovery:SrsDiscovery"
```

Two base classes, one per thing that answers a scan:

| Base class | A plugin scans for | Used by |
|---|---|---|
| `InstrumentDiscovery` | Instruments | `testerkit discover`, `testerkit station setup`, `testerkit fixture setup` (for its built-in instruments) |
| `FixtureDiscovery` | A self-identifying fixture: a controller, an ID chip or reader | `testerkit fixture setup` |

Both take the same two methods, `discover()` and `get_info(resource_name)`, and a `name`. The plugin is found by its `name`: `testerkit station setup --protocol srs` scans only it. TesterKit loads every entry point in the `testerkit.discovery` group when `testerkit.instruments.discovery` is imported; a plugin that fails to import is skipped with a debug log message, so check that it loads if `srs` never appears in the scan.

## Integration Patterns

### pytest (Recommended)

Station roles become fixtures automatically:

```python
# Station config has dmm and psu → fixtures auto-registered
def test_output_voltage(context, psu, dmm, measure):
    # context exposes the active run's DUT, station, and condition values;
    # get_param("vin", 5.0) reads a sweep/condition input (default 5.0).
    # See: reference/pytest/fixtures.md
    psu.ch_1.voltage_setpoint = context.get_param("vin", 5.0)
    try:
        psu.ch_1.output_enabled = True
        measure("output_voltage", dmm.voltage_dc)
    finally:
        psu.ch_1.output_enabled = False
```

### Custom Fixture Override

Customize a station instrument with a wrapper fixture that has its own name and takes the role directly (taking the whole `instruments` dict would take every role):

```python
# tests/conftest.py
import pytest

@pytest.fixture(scope="session")
def powered_psu(psu):
    """PSU with safety defaults."""
    psu.ch_1.current_limit = 0.5  # Safety limit
    yield psu
    psu.ch_1.output_enabled = False  # Always disable on teardown
```

### Standalone Script

```python
#!/usr/bin/env python3
import pyvisa
from testerkit import Mock

def measure_voltage(resource: str, mock: bool = False) -> float:
    if mock:
        dmm = Mock(object, query={"MEAS:VOLT:DC?": "3.31"})
    else:
        rm = pyvisa.ResourceManager('@py')
        dmm = rm.open_resource(resource)

    try:
        voltage = float(dmm.query("MEAS:VOLT:DC?"))
        return voltage
    finally:
        if not mock:
            dmm.close()

if __name__ == "__main__":
    import sys
    mock = "--mock" in sys.argv
    v = measure_voltage("TCPIP::192.168.1.100::INSTR", mock=mock)
    print(f"Voltage: {v} V")
```

## Traceability

A measurement row records `instrument_role` (and `instrument_channel` when the connection names one) when the test iterates `context.connections`; a measurement taken outside that loop has no active connection to name. The run records each instrument with `role`, `definition`, `resource_name`, `serial_number`, `model`, `firmware`, calibration fields, `identity_source`, `cal_source` and a `connected` flag; the calibration fields come from the driver or the instrument asset (see below). For the column layout, see the [parquet schema](../../reference/data/parquet-schema.md).

### Instrument Asset Files

An instrument asset records one physical unit's serial number and calibration. The unit's manufacturer and model live in its definition, not in the asset:

```yaml
# assets/keysight_34461a_MY12345678.yaml — any file name works
instrument: keysight_34461a        # the instrument definition this unit is a copy of
serial_number: "MY12345678"        # quoted: a serial is text
cal_last: 2024-06-15
cal_due: 2025-06-15
cal_certificate: "CAL-2024-1234"
cal_lab: "Acme Calibration"
location: Lab A
```

```yaml
# stations/bench_1.yaml
instruments:
  dmm:
    type: dmm
    driver: drivers.dmm.DMM
    resource_name: "TCPIP::192.168.1.100::INSTR"
    definition: keysight_34461a     # the asset above is found through this
```

At connect, the driver reports its model and serial (`manufacturer`, `model`, `serial` attributes when `manufacturer` is set, otherwise an `*IDN?` reply, with the attributes filling what it leaves out). TesterKit finds the asset whose `instrument:` is the role's `definition:` (or a definition that one builds on with `base:`) and whose `serial_number` equals the reported serial (surrounding spaces are ignored; the comparison is otherwise case-sensitive). At run start TesterKit looks once with only the role's own `serial_number:`, then again at connect with the reported serial. The role's name takes no part. A role with no `definition:`, or with neither a reported serial nor its own `serial_number:`, finds no asset; a mocked role never looks one up.

- **Calibration is configuration.** `cal_due`, `cal_last`, `cal_certificate` and `cal_lab` come from the asset. TesterKit warns when the asset's `cal_due` is past or less than 30 days away; a date the driver reports does not raise this warning.
- **A driver can report its own date.** A `cal_due` attribute on the driver (a date, a datetime or an ISO date string) is read at connect and kept apart from the asset's. The run's `cal_due` is the driver's when reported, else the asset's.
- **The run says which.** Each instrument record has `identity_source` and `cal_source`, each `reported` (from the driver), `config` or `none`. For identity, `config` means the role's `serial_number` pin; for calibration, it means an asset record supplied the date.

`definition:` on the station role also points at the catalog entry the capability matcher reads; see the [catalog schema](../../reference/instruments/schema.md). `testerkit station check` shows, per role, where identity and calibration came from and the due date (a `calibration config` line means an asset supplied it); see [Configuring stations](../../how-to/configuration/configuring-stations.md#check-the-bench). The full asset reference, including station and fixture assets, is in [Configuring stations](../../how-to/configuration/configuring-stations.md#instrument-assets).

## Next Steps

- [Custom drivers](../../how-to/configuration/custom-drivers.md) — Build a non-VISA driver
- [Mock Mode](../../how-to/configuration/mock-mode.md) — Testing without hardware
- [Stations](../../concepts/configuration/stations.md) — Station architecture
