# Inputs and outputs

An input is a condition a reading was taken under, such as 5 V applied to a board. An output is another value the test records without a limit, such as a room temperature or a waveform. This test records one of each, then makes a [measurement](measurements.md), a number saved with its outcome:

```python
# tests/test_conditions.py
V_RAIL = {"low": 3.2, "high": 3.4, "unit": "V"}


def test_rail_with_conditions(verify, observe, context, psu, dmm) -> None:
    """Check the rail and record the input voltage, as set and as read back."""
    psu.set_voltage(5.0)
    context.configure("vin", 5.0, unit="V")
    psu.enable_output()
    observe("vin_actual", psu.measure_voltage(), unit="V")
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

[pytest](https://docs.pytest.org/en/stable/), a testing library, runs the test and passes in its [arguments](tests.md#arguments). `psu` and `dmm` are the [mock](../stations/mocks.md) power supply and multimeter of the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), defined in `conftest.py`, pytest's file for shared definitions. The others are from TesterKit: `verify` judges a number against a limit, `observe` saves an output, and `context.configure` saves an input. The tests here leave the supply on; [Write a test](write-a-test.md) shows a safe end.

TesterKit's `show` command prints the output as `observed`, under the test, and the input after `at`, beside the measurement:

```text
Step Results:
   0. test_rail_with_conditions: passed (1 measurements)
      observed vin_actual=5

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
```

Without the input, the result says that the rail was at 3.31 V, but not at which input voltage. The output shows what the supply reported just before; this mock always reports 5 V.

## Inputs

`context.configure` only records: `psu.set_voltage` sets the supply, and TesterKit doesn't take inputs from such calls. On the [measurements screen](../operator-ui/measurements.md), the readings of each combination of inputs are drawn as a group of their own.

Record the value you set as the input, and the value you read back as an output. On real hardware a read-back varies a little, and as an input it would split those groups.

**Set inputs before the readings.** Before the first reading, a second `configure` of a name replaces the value. After a `verify`, `measure` or `observe` in the same step or vector, every `configure` there is an error, also with the same value:

```text
ConfiguredAfterReading: vin was 5.0 when v_rail was measured, so it can't change to 5.5 in the same place.
Use a sweep to measure at several values.
```

Each pass of a [vector loop](sweeps.md) is a new place. A number that a [prompt](prompts.md) with a `limit:` saves as a measurement is a reading; any other answer isn't, and neither is what TesterKit records from an instrument call. For several values, use a [sweep](sweeps.md), which runs the test under each condition.

## Outputs

`observe` takes numbers, and also what `verify` can't judge: text such as a firmware version, a list of numbers or of texts, a waveform, or a file given as a Python `Path`.

An unjudged number saved with `measure` is a measurement, which the measurements screen can draw across runs. That screen draws no outputs.

**A second `observe` with the same name replaces the first,** and TesterKit gives a warning with both values:

```text
'temp' was observed twice in test_rail: 1 was replaced by 2.
To keep both, use two names, or stream("temp", value) for many values.
```

To keep both, use two names. For many values of one signal, use [`stream`](stream-a-signal.md). The same value twice gives no warning. For a list, a trace or a file, both are stored and the test links only to the second.

Each condition of a [sweep](sweeps.md) keeps its own value, and so does the test around a loop over `vectors`. The same holds for a value saved on the run. Driver calls that TesterKit [records](../stations/recorded-calls.md) by itself give no warning.

When a line stops the test, such as a failed `verify`, only the inputs and outputs recorded before it are saved, so call `observe` before `verify`.

`show` leaves out the units of inputs and outputs. The saved run has them.

A test reads them back from [`context.inputs`](../reference/python-context.md#contextinputs) and [`context.outputs`](../reference/python-context.md#contextoutputs), or from the fixtures `inputs` and `outputs`.

## Automatic inputs

The values of a sweep are recorded as inputs without a call to `configure`. In this test from the `02-verify` example, `testerkit_sweeps` lists the values for the argument `vin`. It is a [marker](https://docs.pytest.org/en/stable/how-to/mark.html), a label above a test that pytest reads. `V_RAIL` is the same limit as before:

```python
# tests/test_rail.py (excerpt)
@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5]}])
def test_rail_holds_across_input(verify, psu, dmm, vin: float) -> None:
    """Sweep input voltage; every reading becomes its own row in the log."""
    psu.set_voltage(vin)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=3.3
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5.5
```

The same happens with pytest's own [`parametrize`](https://docs.pytest.org/en/stable/how-to/parametrize.html#pytest-mark-parametrize-parametrizing-test-functions), and with a [parameter](../sequences/parameters.md), a value given to a test by a [sequence](../sequences/sequences.md), the YAML file that lists what to run.

**A default is not recorded,** such as `vin=5.0` in the function itself.

Automatic inputs have no unit. `context.configure("vin", vin, unit="V")` in the test adds one.

**`configure` doesn't select a band.** Swept values and parameters do, from [bands](../limits/bands.md), limits that differ by condition.

## Run-level values

Some values hold for a whole [run](../runs/runs.md), the results of testing one unit once. Record them with `context.configure` and `context.observe`, the full form of `observe`, in a [session fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#scope-sharing-fixtures-across-classes-modules-packages-or-session), a pytest function that runs once for all tests. There, both save to the run:

```python
# conftest.py (addition)
@pytest.fixture(scope="session", autouse=True)
def bench_conditions(context) -> None:
    """Record what holds for the whole run."""
    context.configure("cooling", "fan on")
    context.observe("room_temp", 23.5, unit="degC")
```

With `autouse=True`, no test has to ask for it. Inside a test, add `level="run"` to `context.configure`, `context.observe` or `observe`.

`testerkit show` lists them above the steps:

```text
  Inputs: cooling=fan on
  Outputs: room_temp=23.5
```

TesterKit's [`export`](../analysis/exports.md) command writes them as JSON:

```text
  "run_inputs": {
    "cooling": "fan on"
  },
  "run_outputs": {
    "room_temp": 23.5
  }
```

## Linked evidence

For a [waveform](waveforms.md), TesterKit stores the samples separately and saves a reference to them as the output. This test runs in the [`08-waveform-evidence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/08-waveform-evidence), where `conftest.py` defines `scope`, a mock oscilloscope. The supply driver there has no call to switch the output on:

```python
# tests/test_overshoot.py
def test_overshoot(observe, verify, psu, scope) -> None:
    """Save the output waveform and judge its overshoot."""
    psu.set_voltage(5.0)
    waveform = scope.capture()
    observe("scope_step", waveform)
    overshoot = max(waveform.Y) - 5.0
    verify("overshoot", overshoot, limit={"low": 0, "high": 0.5, "unit": "V"})
```

`waveform.Y` is the list of samples. `show` prints the reference, which starts with `channel://`:

```text
      observed scope_step=channel://scope_step?session=766726db-e51b-479b-9fe8-ff304716b5e1&sample_offset=0&instrument_role=&instrument_channel=&uut_pin=

Measurements:
  overshoot: 0.0373269851 V [passed]  limit 0 to 0.5
```

A waveform or [file](attach-a-file.md) saved with `observe` is linked to every measurement that the same test makes under the same condition, whatever their names or order. The [run's page](../operator-ui/run-page.md) shows the link.

## Related pages

- [Record a value](record-a-value.md): choose the right function.
- [Context](context.md): what else `context` gives a test.
- [Data model](../data/data-model.md): where inputs and outputs are saved.
