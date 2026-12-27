# Run without hardware

At the end, your tests run on any computer, with mocks that return the readings you chose. You need [tests](../tests/write-a-test.md) and a [station file](stations.md). [Mocks](mocks.md) explains how they take the place of your drivers.

The commands run in the folder of the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), which contacts no instrument.

## Mock option

Start `pytest` in the project folder, with mocks on:

```bash
pytest -v --mock-instruments --use-auto-answers
```

```text
sequences/rail.yaml::rail_within_spec PASSED                             [ 11%]
sequences/rail.yaml::rail_holds_across_input[vin=3.3] PASSED             [ 22%]
...
sequences/rail.yaml::no_load_voltage PASSED                              [100%]

testerkit: phase 'development'
9 passed in 1.84s
```

`--use-auto-answers` gives [auto answers](../tests/automatic-answers.md), because one step asks the operator a question. **Don't use `--use-auto-answers` with real instruments:** it answers the operator's questions, including those about safety.

To leave out the option, write `mock_instruments: true` in `testerkit.yaml`, as the example does. Start `pytest` in the project folder: from `tests/`, this setting isn't read, and without another mock option the real instruments are contacted. On the bench, `--no-mock-instruments` connects to them.

## Mock values

A mock returns only what you give it. Add `mock_config` to each role, with the driver's method names and the readings of a good unit:

```yaml
# stations/bench_01.yaml (under instruments:)
dmm:
  type: dmm
  driver: drivers.DMM
  resource_name: TCPIP::192.168.1.102::INSTR
  mock_config:
    measure_dc_voltage: 3.31
    measure_dc_current: 0.042
```

Methods that only set something, such as `set_voltage`, need no entry. If a test stops with `got no value (None)`, the method it reads is missing here or misspelled.

If your instruments are defined in `conftest.py`, give the values [to `Mock`](mocks.md#mock) there.

## Failing value

Check that the test can fail. Change `measure_dc_voltage` to `4.0` and run one step:

```bash
pytest -v --mock-instruments -k rail_within_spec
```

```text
sequences/rail.yaml::rail_within_spec FAILED                             [100%]
...
E   testerkit.execution.verify.LimitFailure: v_rail = 4.0 V fails limit 3.234 ≤ v_rail ≤ 3.366 V
```

Set the value back to `3.31`.

## Mocked method

To keep a fault in the sequence, give one step its own reading with `mocks`. Here `ovp_path` tests what happens at overvoltage. The other steps still read 3.31 V:

```yaml
# sequences/rail.yaml (under steps:)
- name: ovp_path
  test: tests/test_rail.py::test_ovp_path
  mocks:
    - {target: dmm.measure_dc_voltage, return_value: 4.5}
```

```bash
pytest -v --mock-instruments -k "ovp_path or no_load"
testerkit show <run id>
```

`testerkit runs` lists the run ids. The end of the output shows both readings:

```text
Measurements:
  v_overvoltage: 4.5 V [passed]  limit 4 to 5
  v_rail: 3.31 V [passed]  limit 3.234 to 3.366
```

A sequence with `mocks` [runs only in `development`](mocks.md#mocks-and-phases).

## Driver tests

A mock replaces the driver, so these runs don't test the driver's own code. To test that without the instrument, replace the connection below it. This driver isn't in the example:

```python
# drivers/simple_meter.py
import pyvisa


class Meter:
    def __init__(self, resource_name):
        self._link = pyvisa.ResourceManager().open_resource(resource_name)

    def measure_dc_voltage(self):
        return float(self._link.query("MEAS:VOLT:DC?"))
```

The test answers the command with the text a meter would send. pytest's [`monkeypatch`](https://docs.pytest.org/en/stable/how-to/monkeypatch.html) puts the replacement connection in place and removes it afterwards:

```python
# tests/test_meter_driver.py
from types import SimpleNamespace

import pyvisa
from drivers.simple_meter import Meter


def test_reading_is_volts(monkeypatch):
    link = SimpleNamespace(query={"MEAS:VOLT:DC?": "+3.31000E+00\n"}.get)
    visa = SimpleNamespace(open_resource=lambda resource_name: link)
    monkeypatch.setattr(pyvisa, "ResourceManager", lambda: visa)

    meter = Meter("TCPIP::192.168.1.102::INSTR")

    assert meter.measure_dc_voltage() == 3.31
```

```bash
pytest -v --no-sequence tests/test_meter_driver.py
```

```text
tests/test_meter_driver.py::test_reading_is_volts PASSED                 [100%]
```

`--no-sequence` is needed because the project has a default sequence, and this test isn't in it. If pytest reports `No module named 'drivers'`, add the [`pythonpath` setting](drivers.md#driver-path) to the pytest settings file your project already has.

## Related pages

- [CI](../deployment/ci.md): run the tests automatically after each change.
- [Auto answers](../tests/automatic-answers.md): answer the operator's questions without an operator.
- [Drivers](drivers.md): the classes a mock replaces.
