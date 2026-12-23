# Waveforms

A scope gives you a thousand numbers and a time axis. This page shows how to keep the trace with the run and judge something you work out from it.

If you only save the overshoot, a failure tells you it was 0.56 V and not whether it was a slow loop or a loose probe. With the trace, you can look.

For one number, use [`verify`](record-a-value.md). For a signal you record while the test runs, use a [live stream](live-streams.md).

## Keep the trace, judge a number

```python
# tests/test_step.py
def test_step_response(powered, scope, observe, verify):
    wf = scope.capture()
    observe("v_out_trace", wf)
    verify("overshoot", max(wf.Y) - 5.0, limit={"high": 0.5, "unit": "V"})
```

A trace has no limit of its own, so `observe` saves it and `verify` judges the number you worked out. Save first: a failed `verify` ends the test, and the bad trace is the one you want.

```text
E   testerkit.execution.verify.LimitFailure: overshoot = 0.5559676941209366 V fails limit overshoot ≤ 0.5 V
```

```text
Measurements:
  overshoot: 0.555967694 V [failed]  limit <= 0.5
```

## Make a `Waveform` in your driver

`scope.capture()` returns a `Waveform`. Most scope drivers return a list or a NumPy array, so wrap it there once:

```python
from testerkit import Waveform

wf = Waveform(dt=1e-6, Y=samples, attributes={"unit": "V"})
```

| Field | What it is |
|---|---|
| `Y` | The samples: a list or a NumPy array |
| `dt` | Seconds between two samples. Required |
| `t0` | When the first sample was taken, if you know it |
| `attributes` | Anything else worth keeping. The unit goes here |

Take `dt` from the scope, not from the setting you sent it. A scope may choose another sample rate than you asked for, and then every time you read off the trace is wrong.

## Look at it

On the run's page, open **Channels** in the header and choose `v_out_trace`. You can zoom with the slider under the plot. If the run has several captures, they're drawn over each other with the latest in the strongest color.

On the **Measurements** tab, "View Channel (v_out_trace)" downloads the data instead.

**A waveform is always drawn whole.** The plot is thinned only above 20,000 rows, and a waveform is one row however long it is. Thinning concerns [streams](live-streams.md#look-at-it).

## One trace per vector

In a [sweep](sweeps.md) nothing changes. Each vector saves its own trace and links to it:

```python
@pytest.mark.testerkit_sweeps([{"load": [0.0, 0.5, 1.0]}])
def test_load_step(load, eload, scope, observe):
    eload.set_current(load)
    observe("v_out_trace", scope.capture())
```

## Good to know

- **Put the unit in `attributes`.** `Waveform(dt=1e-6, Y=samples, unit="V")` runs without a message, and the unit is lost.
- **The time step is called `dt`.** Any other name, `sample_interval` for one, stops the test with `dt  Field required`.
- **A plain list has no time axis.** `observe("trace", [1.0, 2.0])` saves the numbers, but not when they were taken.
- **Give two captures in one test two names.** With the same name both are saved, but the test links only to the last.
- **`verify` and `measure` refuse a waveform.** They take one number.

To read traces back in Python, see [Read channel data](../analyze-results/read-channel-data.md).

OPEN: the link to the page that reads channels back must be checked when that page exists.
