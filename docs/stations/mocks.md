# Mocks

A mock is an object that takes the place of a driver and returns the values you gave it. With one, `dmm.measure_dc_voltage()` returns 3.31 and no multimeter is contacted.

The test stays the same, so it runs on a computer without the bench. A pass then shows that the test runs and judges its reading. It says nothing about a unit.

## Mock

`Mock` makes one from a [driver](drivers.md), the Python class that talks to an instrument. This is from the [`01-vanilla` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/01-vanilla), which defines its instruments in code:

```python
# conftest.py (excerpt)
from testerkit import Mock


@pytest.fixture(scope="session")
def dmm(mock_instruments) -> DMM:
    if mock_instruments:
        return Mock(DMM, measure_dc_voltage=3.31, measure_dc_current=0.042)
    return DMM(resource="TCPIP::192.168.1.102::INSTR")
```

`DMM` is the example's driver class. `mock_instruments` is a fixture from TesterKit: true when mocks are switched on for the run. Without them, this code connects to the address.

The mock counts as a `DMM` for Python's `isinstance`, but none of the driver's code runs. A method without a value does nothing and returns `None`. A name that `DMM` doesn't have is an `AttributeError`.

With a [station file](stations.md), you don't write this code. TesterKit makes the mocks, with values from the file.

## Whole bench

`pytest --mock-instruments` replaces every instrument of the station. The first of these that is set decides:

1. `--mock-instruments` or `--no-mock-instruments` on the command line
2. the `TESTERKIT_MOCK_INSTRUMENTS` environment variable: [on or off](../reference/environment-variables.md)
3. `mock_instruments` in the selected [profile](../profiles/profiles.md)
4. `mock_instruments` in `testerkit.yaml`

If none is set, the run connects to the real instruments.

A [sequence](../sequences/sequences.md) can't have this setting, because it has to run unchanged on real instruments and with mocks.

A script that uses [`connect()`](../reference/python-connect.md) follows the last three, and `mock=True` or `mock=False` in the call replaces them. A run has one value from its start to its end: `connect()` in a test, and in a program the run starts, uses it, and refuses a different `mock`.

## Mocked role

`mock: true` replaces one [role](roles.md), for example while the multimeter is away. The other instruments are real:

```yaml
# stations/bench_01.yaml (under instruments:)
dmm:
  type: dmm
  driver: drivers.DMM
  resource_name: TCPIP::192.168.1.102::INSTR
  mock: true
  mock_config:
    measure_dc_voltage: 3.31
```

`--no-mock-instruments` doesn't turn this one off. Remove the line when the instrument is back.

## Mocked method

`mocks` on a sequence step replaces single methods while that step runs. In the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), the step `ovp_path` tests what happens at overvoltage, so it needs a reading that is too high:

```yaml
# sequences/rail.yaml (under steps:)
- name: ovp_path
  test: tests/test_rail.py::test_ovp_path
  mocks:
    - {target: dmm.measure_dc_voltage, return_value: 4.5}
```

`target` is the role and the method. The other settings are those of Python's [`patch.object`](https://docs.python.org/3/library/unittest.mock.html#patch-object). For example, `side_effect: [1.0, 2.0]` returns a different value for each call. In Python, the marker `@pytest.mark.testerkit_mocks([...])` takes the same list. [Run without hardware](run-without-hardware.md#mocked-method) runs this step.

To test what happens when a call fails, use the marker. In YAML, the name of an error is only text, so nothing is raised:

```python
@pytest.mark.testerkit_mocks([
    {"target": "dmm.measure_dc_voltage", "side_effect": TimeoutError("no reply")},
])
def test_lost_meter(dmm):
    with pytest.raises(TimeoutError):
        dmm.measure_dc_voltage()
```

**With `mocks`, the instrument stays real.** Without the settings above, the run still connects to the real instrument, and the test's other calls reach it: `psu.set_voltage(5.0)` sets a real voltage.

A misspelled role in `target` gives a warning, and nothing is replaced.

## Mock values

`mock_config` in the station file gives a role's values, by method name:

| Value | The method returns |
|---|---|
| `3.31` | 3.31 |
| `{nominal: 3.31, sigma: 0.02}` | a new random value each time, normally distributed around 3.31 |
| `{"MEAS:VOLT?": "3.31"}` | the entry for the method's first argument, or `None` |

`Mock` takes the same values, and also a function, which is called with the method's arguments.

**A station's mock accepts any method name.** One that isn't in `mock_config`, or is misspelled there, returns `None` and gives no warning. `verify` then stops the test:

```text
EmptyReading: verify('v_rail', ...) got no value (None), so nothing could be judged. Check that the function or driver call that reads it returns a value, and that a mocked instrument has a mock value for it.
```

`mock_config` works for methods only. If your driver has readings without brackets, such as `dmm.voltage`, the station's mock returns a function there, and `verify` stops with `expected a numeric scalar`.

## Mocks and phases

A [phase](../profiles/phases.md) with the policy [`require_real_hardware`](../profiles/policies.md#real-hardware) refuses mocks. Every phase but `development` has it unless you turn it off. A run that uses a mock doesn't start there:

```text
ERROR: phase 'production': the run does not start:
  - policy 'require_real_hardware' (built in): mock instruments are on (mock_instruments in testerkit.yaml). Fix: turn them off for this run, or set `require_real_hardware: false` under phases.production in testerkit.yaml
```

`mock: true` on a role the run uses and `mocks` on a step are refused in the same way. A mocked role that a test asks for only while it runs, with TesterKit's fixture `instrument`, as in `instrument("dmm")`, stops the run at that step. A `Mock` that your own code makes without asking `mock_instruments` isn't noticed.

## Which instruments were mocks

Each run saves which instruments were mocks. `testerkit show`, the [run page](../operator-ui/run-page.md) and the HTML and PDF report name the mocks that the run used, each site's own. The report's table of instruments also says **(mock)** beside each one. A mock instrument that the station declares and the run never connected is not named.

When the run also used real instruments, `(mock: dmm)` follows each measurement that is known to come from that mock: one saved with its [connection](../fixtures/connections.md#pins-in-results). A measurement without a connection has no such note, so read the list for the run. When every instrument the run used is a mock, the list alone says so.

A role that the run used both as a mock and as the real instrument, such as through `testerkit.connect()`, is named as a mock for the whole run, and so are all its measurements.

The list is there while the run goes on too, and for a run that was killed. Runs saved by 0.7 show it too.

Before a test runs, only what your files declare is known. `pytest` then says so in these lines, also with `-q`:

```text
testerkit: mock instruments on this station: dmm
testerkit: mocked methods in these tests: psu (measure_current)
```

The second line names the methods that `mocks` on a step, or the marker, replace in an instrument of the station. **`testerkit show`, the run's page and the report don't name these replaced methods.**

## Related pages

- [Run without hardware](run-without-hardware.md): set the values and try your tests.
- [Phases](../profiles/phases.md): why `development` is different.
- [CI](../deployment/ci.md): run the tests automatically after each change.
