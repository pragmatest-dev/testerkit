# Waveforms

A waveform is a list of samples taken at a fixed time interval, such as an oscilloscope trace. This test, from the [`08-waveform-evidence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/08-waveform-evidence), saves the trace of a supply switching to 5 V and judges two numbers worked out from it:

```python
# tests/test_psu_step_response.py (excerpt)
def test_psu_step_response(observe, verify, psu, scope) -> None:
    psu.set_voltage(5.0)

    wf = scope.capture()
    observe("scope_step", wf)

    rise_us = compute_rise_time_us(wf, v_final=5.0)
    overshoot_v = compute_overshoot_v(wf, v_final=5.0)

    verify("rise_time_us", rise_us, Limit(low=0, high=20, unit="us"))
    verify("overshoot_v", overshoot_v, Limit(low=0, high=0.5, unit="V"))
```

[pytest](https://docs.pytest.org/en/stable/), a testing library, runs the test and passes in its [arguments](tests.md#arguments). `psu` and `scope` are a power supply and an oscilloscope, defined in `conftest.py`, pytest's file for shared definitions. Both are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. The two `compute_` functions are in the test file, and `Limit` is TesterKit's class for a limit. The test leaves the supply at 5 V; [Write a test](write-a-test.md) shows a safe end.

`observe` and `verify` are from TesterKit. `verify` judges a number against a limit; given a waveform, it stops the test with an error, as `measure` does. `observe` saves the trace, as the evidence behind the numbers: an overshoot of 0.6 V is only a peak, and the trace also shows how the voltage settled. TesterKit links the trace to both numbers because the same test saved them. If the number alone is enough, leave out `observe`.

## Waveform

`scope.capture()` returns a `Waveform`, a TesterKit class. Here is a short one written by hand, with samples 1 µs apart:

```python
from testerkit import Waveform

wf = Waveform(dt=1e-6, Y=[0.0, 2.6, 4.9], unit="V")
```

- **`Y`** holds the samples.
- **`dt`** is the time between two samples, in seconds.
- **`t0`** is the date and time of the first sample, as a Python `datetime`. It is optional.
- **`unit`** is the unit of the samples. It is optional, and saved with the trace. Giving the same trace a second, different unit, also in `observe(..., unit=...)`, is an error.
- **`attributes`** holds other facts, such as the scope channel. Traces saved under one name in one start of pytest share the attributes of the first.

`observe` also takes a plain list of numbers, but then the time between them is not saved.

## XY data

`XYData` is for a curve over something other than time, such as current over voltage. It holds pairs of values, with a name and a unit for each axis. This test, an addition to the example, saves a diode's curve, with fixed numbers in place of readings:

```python
# tests/test_diode.py
from testerkit import XYData


def test_diode_curve(observe, verify) -> None:
    """Save the curve of a diode and judge its last value."""
    curve = XYData(
        x=[0.5, 0.6, 0.7],
        y=[0.0001, 0.002, 0.045],
        x_name="Forward voltage",
        x_unit="V",
        y_name="Current",
        y_unit="A",
    )
    observe("diode_curve", curve)
    verify("current_at_0v7", curve.y[-1], limit={"low": 0.03, "high": 0.06, "unit": "A"})
```

`limit` is a dictionary here, which `verify` takes as well as a `Limit`.

Give `x` and `y` the same length. TesterKit doesn't check it: an uneven curve is saved, but the browser can't draw it.

## Storage

`observe` stores the trace apart from the results and saves a reference to it as the test's [output](inputs-and-outputs.md#outputs). TesterKit's `show` command prints the reference after `observed`:

```text
Step Results:
   0. test_psu_step_response: passed (2 measurements)
      observed scope_step=channel://scope_step?session=1a7ff7b5-92de-49ee-b00e-a4a113e38b21&sample_offset=0&instrument_role=&instrument_channel=&uut_pin=

Measurements:
  rise_time_us: 10 us [passed]  limit 0 to 20
  overshoot_v: 0.0368791023 V [passed]  limit 0 to 0.5
```

`channel://` means that a waveform is stored in a [channel](../data/channels.md), a named series of samples or traces. `sample_offset` says which trace of the session it is in the channel, counted from 0. `session` identifies the [session](../data/sessions.md), here one start of pytest. The remaining parts name the instrument, its channel and the pin. `observe` leaves them empty; TesterKit can fill them when it [records a driver call](../stations/recorded-calls.md) itself.

`XYData` is stored as a [file](../data/files.md) in NumPy's `.npz` format, and its reference starts with `file://`:

```text
      observed diode_curve=file://2026-12-26/1b853a5b-3910-4334-9501-cfb4dae4523d/diode_curve.npz
```

A [run](../runs/runs.md) is the results of testing one unit once. When you [delete old data](../data/manage-data.md), traces and curves that a saved run refers to are kept.

## Evidence link

A saved trace belongs to the measurements, the numbers saved by `verify`, that the same test makes under the same condition. Their names and order don't matter. In a [sweep](sweeps.md), which runs a test under several conditions, each condition has its own trace.

On the [run's page](../operator-ui/run-page.md) in the browser, the Measurements tab has a column named Saved. It shows "1 capture" beside each of the two numbers. A click leads to a small preview of the trace, which opens the plot. An `XYData` curve counts as a file there.

**Give each trace its own name.** A second `observe` of a name under the same condition stores both traces, links the test only to the second, and gives a warning.

**Save the trace before judging it.** A failed `verify` stops the test, so an `observe` after it never runs, and the failure has no trace.

**Give each trace in a test its own name.** With the same name twice, both traces are stored, but the test refers only to the last.

## Display thinning

The stored trace keeps every sample, and the test calculates from all of them. Only the display is thinned. When you open a trace of more than 20,000 samples on the run's page, TesterKit draws a selection of them. It keeps the lowest and highest sample of each short stretch, so a spike of one sample stays visible. A project can [change the number](../data/storage-settings.md).

## Related pages

- [Capture a waveform](capture-a-waveform.md): save a trace and judge numbers from it.
- [Attach a file](attach-a-file.md): save a photo or a log.
- [Channels screen](../operator-ui/channels.md): look at stored traces.
- [Python types](../reference/python-types.md): every field of `Waveform` and `XYData`.
