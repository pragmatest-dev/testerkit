# Record a value

At the end of this page, one test saves a condition, a read-back, a signal over time and two readings, each with the function that fits. Read [Measurements](measurements.md) and [Inputs and outputs](inputs-and-outputs.md) first.

## Function choice

| You have | Use | Can it fail the test? |
|---|---|---|
| A number with a limit | `verify` | Yes, outside the limit |
| A number to compare between runs, without a verdict | `measure` | No, whatever the number |
| A condition you set | `context.configure` | No |
| Any other result, such as a read-back, a text or a file | `observe` | No |
| Samples of one signal over time | `stream` | No |

This test uses them all, in a copy of the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), whose instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values:

```python
# tests/test_rail_report.py
import time

V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_rail_report(context, powered_psu, dmm, verify, measure, observe, stream) -> None:
    """Record the conditions, a signal, a reading and a judged reading."""
    context.configure("vin", 5.0, unit="V")
    observe("vin_readback", powered_psu.measure_voltage(), unit="V")
    for _ in range(5):
        stream("v_rail_log", dmm.measure_dc_voltage(), unit="V")
        time.sleep(0.1)
    measure("input_current", powered_psu.measure_current(), unit="A")
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

`powered_psu` is the fixture from [Write a test](write-a-test.md#safe-exit): it applies 5 V and switches the supply off after the test. `dmm` is the multimeter from the example's `conftest.py`. The other arguments come from TesterKit.

Run it with `pytest tests/test_rail_report.py`. `testerkit show` with the run's ID then prints, in part:

```text
Step Results:
   0. test_rail_report: passed (2 measurements)
      observed vin_readback=5

Measurements:
  input_current: 0.042 A [done]  at vin=5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
```

## Judged reading

`verify` compares the number with its limit. Outside the limit, it saves the reading and stops the test at that line, so `verify` comes last here.

`verify` takes numbers only. For a text, it stops the test and names the alternatives:

```text
TypeError: verify('fw', ...): verify takes a number, not text ('1.4.2'). Check it with `assert`, or record it with `observe('fw', value)`.
```

## Unjudged reading

`measure` saves a number as a measurement with the outcome done. Use it when you have no limit yet or want none, such as while characterizing a board. When the number gets a limit, change `measure` to `verify` and keep the name. It takes numbers only, too.

## Condition or result

`context.configure` records what you set, an input. `show` prints it behind each reading, as `at vin=5`. It controls no instrument.

`observe` records what you found, an output. Here that is the voltage the supply reports. Outputs are listed under the test, apart from the measurements.

The values of a [sweep](sweeps.md) become inputs by themselves; don't configure them again.

## Continuous signal

`stream` adds one sample, with its time, to a signal called a [channel](../data/channels.md). Use it for a value you calculate repeatedly, or for the readings of an instrument that isn't in a [station file](../stations/stations.md), such as `dmm` here. The readings of a station's instruments are recorded without it.

Each call with the same name adds a sample to the same channel, also in later tests and runs. With `measure` or `verify`, using a name twice in the same vector is an error.

`show` doesn't list the signal, and `stream` doesn't link it to the test; the **Channels** tab of the [run's page](../operator-ui/run-page.md) lists it. [Stream a signal](stream-a-signal.md) covers both reading and linking it.

An instrument that returns all samples in one reading, such as an oscilloscope, needs no loop: [capture the waveform](capture-a-waveform.md) and save it with `observe`.

## Related pages

- [Capture a waveform](capture-a-waveform.md): save an oscilloscope trace and judge numbers from it.
- [Stream a signal](stream-a-signal.md): record and watch a signal during a test.
- [Channels](../data/channels.md): how signals are stored.
- [Recording functions](../reference/python-verbs.md): every argument.
