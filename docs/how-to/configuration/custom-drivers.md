# Writing custom instrument drivers

TesterKit doesn't ship instrument drivers — you bring your own. This page covers writing a driver, registering it so the platform finds it, and the two hardware-free paths TesterKit supports.

A TesterKit driver is just a Python class. Subclass `VisaInstrument` for SCPI-over-VISA, or `Instrument` for anything else, and add one method per thing your test reads (`measure_voltage()`, `set_voltage()`, …). The method names are whatever your test calls — that's the whole contract.

```python
from testerkit.instruments.visa import VisaInstrument


class MyDMM(VisaInstrument):
    def measure_voltage(self) -> float:
        return float(self.query("MEAS:VOLT?"))

    def measure_current(self) -> float:
        return float(self.query("MEAS:CURR?"))
```

If your instrument speaks SCPI over VISA, [start with `VisaInstrument`](#scpi-instruments-via-visa). For serial, DAQmx, USB, or proprietary protocols, [extend `Instrument` directly](#non-visa-instruments).

**Which base class?**

| Import | Use it for |
|---|---|
| `from testerkit.instruments.visa import VisaInstrument` | SCPI / IEEE 488.2 instruments — wraps PyVISA, adds `query()` / `write()` / `*IDN?` parsing, generates a `pyvisa-sim` config when `simulate=True` |
| `from testerkit.instruments.base import Instrument` | Any protocol you handle yourself — serial, DAQmx, USB, HID, proprietary RPC |

`Mock` is top-level (`from testerkit import Mock`). `Mock(MyDMM, ...)` returns a stand-in that passes `isinstance(x, MyDMM)`, no-ops `connect()`/`disconnect()`, and returns only the values you configure.

Capabilities (what the matcher pairs against parts) live in the catalog YAML you point `definition:` at, not in your driver class — see [catalog schema](../../reference/instruments/schema.md).

---

## SCPI instruments via VISA

For any SCPI / IEEE 488.2 instrument, subclass `VisaInstrument`. The base handles `connect()` / `disconnect()`, `write()` / `query()` / `read()`, `*IDN?` parsing, and generates a pyvisa-sim YAML when `simulate=True`.

```python
from testerkit.instruments.visa import VisaInstrument


class MyDMM(VisaInstrument):
    """Custom SCPI DMM driver."""

    def measure_voltage(self) -> float:
        # Use MEAS:VOLT? (not MEAS:VOLT:DC?) — the auto-generated
        # pyvisa-sim YAML wires `voltage` in sim_config to MEAS:VOLT?.
        return float(self.query("MEAS:VOLT?"))

    def measure_current(self) -> float:
        return float(self.query("MEAS:CURR?"))

    def configure_voltage_range(self, range_val: float | str) -> None:
        if range_val == "AUTO":
            self.write("VOLT:RANG:AUTO ON")
        else:
            self.write(f"VOLT:RANG {range_val}")
```

Usage on real hardware:

```python
dmm = MyDMM("TCPIP::192.168.1.100::INSTR")
dmm.connect()
v = dmm.measure_voltage()
dmm.disconnect()
```

In `simulate=True` mode, the base class generates a pyvisa-sim YAML on `connect()`:

```python
dmm = MyDMM(
    "TCPIP::192.168.1.100::INSTR",
    simulate=True,
    sim_config={"voltage": 5.0, "current": 0.1},
)
dmm.connect()
v = dmm.measure_voltage()   # 5.0
```

### What `sim_config` controls

The auto-generated pyvisa-sim YAML wires `voltage` and `current` from `sim_config` into stateful properties matching `MEAS:VOLT?` and `MEAS:CURR?` queries respectively. Setters (`VOLT {value}`, `CURR {value}`) update that state. You also get:

| sim_config key | Effect |
|---|---|
| `voltage: <float>` | Default value returned by `MEAS:VOLT?`; `VOLT <value>` updates it |
| `current: <float>` | Default value returned by `MEAS:CURR?`; `CURR <value>` updates it |
| `idn: "Vendor,Model,Serial,Firmware"` | Overrides the `*IDN?` response (default: `TesterKit,SimulatedVisa,SN001,1.0`) |
| `responses: {<scpi-cmd>: <response>}` | Static query-response dialogues for any other SCPI command. The response is returned as a literal string. |
| `noise: {<name>: <pct>}` | Adds random noise to the simulated `<name>` value. Useful if your driver implements `simulate` branches by hand. |

If your driver uses non-standard SCPI commands (e.g. `MEAS:VOLT:DC?` instead of `MEAS:VOLT?`), add them via `responses`:

```python
dmm = MyDMM(
    "TCPIP::192.168.1.100::INSTR",
    simulate=True,
    sim_config={"responses": {"MEAS:VOLT:DC?": "5.0"}},
)
```

The response value is the literal string returned to the query. `float("5.0")` works; `float("voltage")` does not. Don't put placeholder names like `"voltage"` in the response — put the actual value.

### Class-level `_sim_responses`

If your driver always needs a particular static SCPI dialogue (e.g. a system query), set it on the class so every instance gets it:

```python
class MyDMM(VisaInstrument):
    _sim_responses = {
        "SYST:ERR?": '0,"No error"',
        "CAL:STAT?": "OK",
    }
```

Per-instance `sim_config["responses"]` merges over `_sim_responses` (instance wins).

---

## Non-VISA instruments

For serial, DAQmx, USB, or any other protocol, subclass `Instrument` and own `connect()` / `disconnect()` plus simulation yourself. The base class gives you `resource`, `simulate`, `sim_config`, `_connected`, four optional identity fields (`manufacturer`, `model`, `serial`, `firmware`), and the context-manager protocol.

### Pattern: serial device

```python
import serial

from testerkit.instruments.base import Instrument


class SerialDMM(Instrument):
    """DMM with serial (RS-232) interface."""

    def __init__(
        self,
        port: str,
        baudrate: int = 9600,
        simulate: bool = False,
        sim_config: dict | None = None,
    ):
        # Pass the port as `resource` so the base records it for traceability.
        super().__init__(resource=port, simulate=simulate, sim_config=sim_config)
        self.baudrate = baudrate
        self._serial: serial.Serial | None = None
        self._sim_voltage = float((sim_config or {}).get("voltage", 0.0))

    def connect(self) -> None:
        if self.simulate:
            self._connected = True
            return
        self._serial = serial.Serial(self.resource, self.baudrate, timeout=1)
        self._connected = True

    def disconnect(self) -> None:
        if self._serial:
            self._serial.close()
            self._serial = None
        self._connected = False

    def measure_voltage(self) -> float:
        if self.simulate:
            return self._sim_voltage
        self._serial.write(b"MEAS:VOLT?\r\n")
        return float(self._serial.readline().decode().strip())
```

### Pattern: NI DAQmx

Guard the import so the driver imports on machines without DAQmx installed (`pip install nidaqmx`):

```python
from typing import Any

from testerkit.instruments.base import Instrument

try:
    import nidaqmx
    from nidaqmx.constants import TerminalConfiguration

    HAS_DAQMX = True
except ImportError:
    HAS_DAQMX = False


class DaqmxAnalogInput(Instrument):
    """NI DAQmx analog input channel."""

    def __init__(
        self,
        physical_channel: str,         # e.g. "Dev1/ai0"
        simulate: bool = False,
        sim_config: dict | None = None,
    ):
        super().__init__(resource=physical_channel, simulate=simulate, sim_config=sim_config)
        self._task: Any = None
        self._sim_voltage = float((sim_config or {}).get("voltage", 0.0))

    def connect(self) -> None:
        if self.simulate:
            self._connected = True
            return
        if not HAS_DAQMX:
            raise RuntimeError(
                "nidaqmx is not installed; pass simulate=True or run under "
                "--mock-instruments for hardware-free tests."
            )
        self._task = nidaqmx.Task()
        self._task.ai_channels.add_ai_voltage_chan(
            self.resource, terminal_config=TerminalConfiguration.RSE
        )
        self._connected = True

    def disconnect(self) -> None:
        if self._task:
            self._task.close()
            self._task = None
        self._connected = False

    def measure_voltage(self) -> float:
        if self.simulate:
            return self._sim_voltage
        return float(self._task.read())
```

### Pattern: proprietary USB / HID

Guard the import so the driver imports on machines without pyusb installed (`pip install pyusb`):

```python
import struct

from testerkit.instruments.base import Instrument

try:
    import usb.core

    HAS_USB = True
except ImportError:
    HAS_USB = False


class USBPowerSupply(Instrument):
    """Power supply with a proprietary HID protocol."""

    VENDOR_ID = 0x1234
    PRODUCT_ID = 0x5678

    def __init__(self, simulate: bool = False, sim_config: dict | None = None):
        super().__init__(
            resource=f"USB:{self.VENDOR_ID:04x}:{self.PRODUCT_ID:04x}",
            simulate=simulate,
            sim_config=sim_config,
        )
        self._device = None
        self._sim_voltage = 0.0
        self._sim_enabled = False

    def connect(self) -> None:
        if self.simulate:
            self._connected = True
            return
        if not HAS_USB:
            raise RuntimeError("pyusb not installed; pass simulate=True for tests.")
        self._device = usb.core.find(idVendor=self.VENDOR_ID, idProduct=self.PRODUCT_ID)
        if self._device is None:
            raise RuntimeError("Device not found")
        self._connected = True

    def disconnect(self) -> None:
        self._device = None
        self._connected = False

    def set_voltage(self, voltage: float) -> None:
        if self.simulate:
            self._sim_voltage = float(voltage)
            return
        packet = struct.pack("<BHf", 0x10, 4, voltage)
        self._device.write(0x01, packet)

    def measure_output_voltage(self) -> float:
        if self.simulate:
            return self._sim_voltage if self._sim_enabled else 0.0
        self._device.write(0x01, struct.pack("<BH", 0x20, 0))
        return float(struct.unpack("<f", bytes(self._device.read(0x81, 64))[:4])[0])
```

### Identity fields on non-VISA drivers

`VisaInstrument` populates `manufacturer` / `model` / `serial` / `firmware` from an `*IDN?` reply of the four standard fields automatically, and leaves them `None` for any other reply. Other drivers can leave them `None`: the instrument then runs without an identity check, with a warning when the station file declares a model or serial number. To have it checked, fill them in in `connect()`:

```python
def connect(self) -> None:
    # ... open the connection ...
    self.manufacturer = "MyVendor"
    self.model = "MyDMM-1000"
    self.serial = self._read_serial_from_device()
    self.firmware = self._read_firmware_version()
```

---

## Running without hardware

Two paths. They behave differently and you pick based on what the test is exercising.

### Platform mock-mode — the default

In station YAML, set `mock: true` and list the method return values under `mock_config:`. The platform substitutes a stand-in for the real driver: your driver class is never instantiated, `connect()` is never called, and methods you listed return the configured values (everything else returns `None`).

```yaml
# stations/my_station.yaml
instruments:
  dmm:
    type: dmm
    driver: my_pkg.MyDMM
    resource_name: "TCPIP::192.168.1.100::INSTR"
    mock: true                       # opt in at the instrument level
    mock_config:
      measure_voltage: 5.0           # dmm.measure_voltage() → 5.0 inside tests
      measure_current: 0.1
      query:                         # dict — first arg is the lookup key
        "MEAS:VOLT?": "5.0"
        "*IDN?": "Vendor,Model,SN1,1.0"
```

`mock_config:` keys are **method names on your driver**, not signal names. Values can be:

- a scalar → returned on every call regardless of args
- a dict → first positional argument is the lookup key (great for SCPI `query()`)
- a callable → invoked with the call's args, return value goes back to the test

Method names you list return the configured value. Method names you don't list are silent no-ops returning `None`, regardless of whether they exist on the real driver class — the platform path uses a generic stand-in, so the typed-method surface isn't there to validate against. A typo in `mock_config:` keys won't raise; it'll just show up as a `None` reading on the row.

`--mock-instruments` (CLI) and `TESTERKIT_MOCK_INSTRUMENTS=1` (env var) force `mock: true` for every instrument in the station. Test code is identical whether the station is real or mocked:

```python
def test_voltage(dmm, verify):
    verify("output_voltage", dmm.measure_voltage())
```

The test calls `dmm.measure_voltage()` whether `dmm` is a real `MyDMM` or the stand-in returning `5.0` from `mock_config:` — pytest never sees the difference. The auto-fixture is registered from the station YAML's `instruments:` keys; see [TesterKit fixtures](../../reference/pytest/fixtures.md#per-role-auto-fixtures). One thing to note: `isinstance(dmm, MyDMM)` is `False` under platform mock-mode (the stand-in isn't a subclass of your driver class). If a test path depends on that check, use the bringup-tier `conftest.py` pattern below where `Mock(MyDMM, ...)` does preserve isinstance.

For per-step `mocks:` overrides in a sequence and resolution order — see [mock-mode.md](mock-mode.md).

### Driver-internal `simulate=True` — when you write the simulation yourself

`Instrument` takes a `simulate: bool` flag on `__init__` and stores it. **What that flag actually does is up to your driver.** The base class does nothing with it; the platform doesn't wire it. If you write `if self.simulate: ...` branches in your methods, those branches run. If you don't, `simulate=True` is silent.

The exception is `VisaInstrument`, which auto-generates a pyvisa-sim YAML on `connect()`. The generator wires exactly two SCPI properties: `voltage` (queries `MEAS:VOLT?`, setter `VOLT {value}`) and `current` (queries `MEAS:CURR?`, setter `CURR {value}`), plus `*IDN?` and whatever static dialogues you list in `sim_config["responses"]`. That covers a DMM measuring DC voltage / current. Resistance, frequency, scope waveforms, PSU output-enable state, anything else — your driver writes its own `if self.simulate:` branches or its own SCPI dialogue entries.

For non-VISA protocols, there is no framework simulation. `Instrument.__init__` stores `simulate=True`; the rest is your code. The DAQmx and serial examples above show the pattern.

Use `simulate=True` when you've put real work into the driver's own simulation logic — a pyvisa-sim setup that holds state, a state machine for a sequencer, a closed-loop model for a PSU — and the test needs to exercise that logic. Otherwise use platform mock-mode (`mock_config:`); it doesn't require any simulation code in the driver at all.

---

## Registering your driver

### Station YAML (production path)

Point `driver:` at your driver class's dotted path. TesterKit loads that class, constructs it with the `resource_name:` you give (as the class's first positional argument), and exposes it to tests as a fixture named after the YAML key (`dmm:` → `dmm` fixture):

```yaml
# stations/my_station.yaml
name: "My Test Station"

instruments:
  dmm:                              # ← becomes the `dmm` pytest fixture
    type: dmm
    driver: my_pkg.drivers.MyDMM    # dotted path to your driver class
    definition: my_pkg.my_dmm       # ← the catalog entry the matcher reads
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

Now `def test_voltage(dmm, verify): ...` resolves `dmm` to a connected `MyDMM` instance.

For [station configuration](configuring-stations.md) details (other `driver:` examples, multi-channel routing, the `definition:` link) see the how-to. For the `definition:` target schema see [catalog schema](../../reference/instruments/schema.md).

### conftest.py (bringup tier — no station YAML yet)

Before you have a station YAML, write the fixture yourself in `conftest.py`. The TesterKit-provided `mock_instruments` fixture is `True` when `--mock-instruments` or `TESTERKIT_MOCK_INSTRUMENTS=1` is set, so the same fixture serves real and mock paths:

```python
# tests/conftest.py
import pytest

from testerkit import Mock
from my_pkg.drivers import MyDMM


@pytest.fixture(scope="session")
def dmm(mock_instruments) -> MyDMM:
    if mock_instruments:
        return Mock(MyDMM, measure_voltage=5.0, measure_current=0.1)
    return MyDMM("TCPIP::192.168.1.100::INSTR")
```

This is the same pattern [tutorial step 2](../../tutorial/02-mock-instruments.md) introduces — `Mock(MyDMM, **values)` returns a `MockMyDMM` instance whose declared methods become no-ops returning your configured values. `isinstance(dmm, MyDMM)` still passes; `dmm.set_voltage(3.3)` is a silent no-op; `dmm.measure_voltage()` returns `5.0`.

Step up to station YAML once you have more than one bench or want capability matching. The platform then auto-registers a `dmm` fixture from `instruments.dmm:` in the YAML, so delete the `dmm` fixture from `conftest.py`. While both define `dmm`, the run stops when it lists the tests, and `testerkit validate` reports it. To add setup or teardown to a station instrument, give the fixture its own name and take the role: `def powered_psu(psu):`.

---

## Testing your driver

Two scopes: testing *the driver class itself* (does its `connect()` open the port? does its `measure_voltage()` parse the response correctly?) is separate from testing *a procedure that uses the driver* (which is what `mock_config:` + the TesterKit plugin handle).

For driver-level tests, exercise whatever simulation pathway you've actually built. If your driver is `VisaInstrument`-based and you only need voltage/current/IDN, the auto-generated pyvisa-sim config covers you:

```python
import pytest

from my_pkg.drivers import MyDMM


def test_measure_voltage_simulated():
    with MyDMM(
        "TCPIP::192.168.1.100::INSTR",
        simulate=True,
        sim_config={"voltage": 3.3},
    ) as dmm:
        assert dmm.measure_voltage() == pytest.approx(3.3, abs=0.001)
```

If your driver needs methods the auto-sim doesn't cover (resistance, frequency, waveform, output-enable state, anything non-voltage / non-current), add static SCPI dialogues via `sim_config["responses"]` for query-shaped methods, or write `if self.simulate:` branches inside the driver. There is no auto-simulation for non-VISA drivers — `Instrument.__init__` stores the `simulate` flag and that's it.

When in doubt for driver-level tests, use `Mock` directly — it doesn't depend on any simulation infrastructure being present:

```python
from testerkit import Mock

from my_pkg.drivers import MyDMM


def test_overrange_handling():
    dmm = Mock(MyDMM, measure_voltage=999.0)
    # exercise your driver-wrapper code that consumes measure_voltage()
```

To gate tests on real hardware availability, register a marker in your project's `conftest.py` and use `-m` to filter:

```python
# conftest.py
def pytest_configure(config):
    config.addinivalue_line("markers", "hardware: requires real instruments")
```

```python
@pytest.mark.hardware
def test_measure_voltage_real():
    with MyDMM("TCPIP::192.168.1.100::INSTR") as dmm:
        v = dmm.measure_voltage()
        assert isinstance(v, float) and v > 0.0
```

Then:

```bash
pytest -m hardware                  # only hardware tests
pytest -m "not hardware"            # only simulation tests (CI default)
```

`hardware` is not a TesterKit-registered marker; the `testerkit_*` markers are listed in [TesterKit markers](../../reference/pytest/markers.md). You own this marker locally.

---

## Best practices

- **Pass `resource=` to the base.** Non-VISA drivers should pass the connection identifier (port, channel, vendor:product) to `super().__init__(resource=...)` so traceability and the operator UI display something meaningful.
- **Guard optional dependencies.** Wrap `import nidaqmx` / `import usb.core` / etc. in a `try / except ImportError` block so the driver imports cleanly on hardware-free hosts.
- **Let the station YAML decide mock vs real.** Don't import any mock class in your driver or test code. `mock: true` + `mock_config:` in the station block is the canonical path; the platform substitutes a stand-in that returns your listed method values. Reach for driver-internal `simulate=True` only when you've written non-trivial simulation logic that the test should exercise.
- **Capabilities live in the catalog, not in code.** Your driver class is just code — TesterKit learns "this is a DMM that measures DC voltage" from the catalog YAML you point `definition:` at. Don't try to declare capabilities via Python mixins or class attributes.

## See also

- [Catalog schema](../../reference/instruments/schema.md) — what an `instruments/<vendor>/<model>.yaml` definition declares (the matcher's contract)
- [Catalog cookbook](../../reference/instruments/cookbook.md) — worked recipes for common datasheet shapes
- [Capabilities](../../concepts/configuration/capabilities.md) — capability model + matching algorithm
- [Configuring stations](configuring-stations.md) — the `driver:` field and the rest of the station YAML
- [Mock mode](mock-mode.md) — `--mock-instruments`, `mock_config:`, the three mock pipelines
- [TesterKit fixtures](../../reference/pytest/fixtures.md) — `instruments`, `instrument`, `pins`, `mock_instruments`, and how per-role auto-fixtures get registered
