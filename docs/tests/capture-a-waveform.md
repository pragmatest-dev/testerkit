# Capture a waveform

At the end of this page, a test saves an oscilloscope trace and judges the rise time and the overshoot worked out from it. The page relies on [Waveforms](waveforms.md), which explains the `Waveform` class and how a trace is linked to its numbers, and on [Limits](../limits/limits.md).

The files are those of a copy of the [`08-waveform-evidence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/08-waveform-evidence), where the oscilloscope and a 5 V supply are [mocks](../stations/mocks.md), objects that take the place of the drivers and return given values.

## Capture

TesterKit has no oscilloscope drivers, so the driver is your own class around your oscilloscope's Python library. Replace the example's `Scope` class and keep the code below it, which generates the mock's trace:

```python
# drivers/scope.py (excerpt)
import vendor_scope

from testerkit import Waveform


class Scope:
    """The bench oscilloscope."""

    def __init__(self, resource: str = "") -> None:
        self.instrument = vendor_scope.open(resource)

    def arm(self) -> None:
        """Wait for one trigger, on the rising edge of channel 1."""
        self.instrument.start_single(channel=1)

    def capture(self) -> Waveform:
        """Return the trace that arm() started."""
        return Waveform(
            Y=self.instrument.read_volts(channel=1, timeout=5),
            dt=self.instrument.sample_interval(),
            unit="V",
            attributes={"channel": "CH1"},
        )
```

`vendor_scope` and its functions are invented: put the calls of your library there. `read_volts` waits for its end, here at most 5 seconds, and returns the samples in volts, as a list or a NumPy array; scale raw codes to volts first. Without a timeout, a missing trigger makes the test wait forever. `sample_interval` returns the time between two samples in seconds. Read it from the oscilloscope: a wrong `dt` makes the rise time wrong.

The example's `conftest.py`, pytest's file for shared definitions, creates `scope` for the tests. A run with mocks gets a mock of `Scope` that returns the generated trace. A real run gets your class: enter the oscilloscope's address there, in `Scope(resource=...)`. Your library must be installed for both, because the file imports it. To run the page without an oscilloscope, keep the example's `Scope` class and add `def arm(self) -> None: ...` to it.

## Safe supply

The test uses the `powered_psu` fixture from [Write a test](write-a-test.md#safe-exit), which sets a current limit and switches the supply off, also after a failure. Add it to `conftest.py`, and add the three functions it calls to the example's supply class:

```python
# drivers/psu.py (excerpt)
class PSU:
    ...  # the rest stays the same

    def set_current_limit(self, amps: float) -> None:
        raise NotImplementedError

    def enable_output(self) -> None:
        raise NotImplementedError

    def disable_output(self) -> None:
        raise NotImplementedError
```

A run with mocks replaces them. For a real supply, put your library's calls in every function of the class.

## Derived readings

`verify` judges numbers, so a function works each number out from the trace. This one, from the example's test file, returns the time from 10 % to 90 % of `v_final`, the nominal 5 V:

```python
# tests/test_psu_step_response.py (excerpt)
import math

from testerkit import Limit, Waveform


def compute_rise_time_us(
    wf: Waveform, *, v_final: float, low: float = 0.1, high: float = 0.9
) -> float:
    low_v = low * v_final
    high_v = high * v_final

    i_low = next((i for i, y in enumerate(wf.Y) if y >= low_v), None)
    i_high = next((i for i, y in enumerate(wf.Y) if y >= high_v), None)
    if i_low is None or i_high is None:
        return math.nan
    return (i_high - i_low) * wf.dt * 1e6
```

If the voltage never reaches 90 %, the function returns `nan`, "not a number", which fails every limit.
TesterKit's `observe` saves the trace, and `verify` judges a number against a `Limit`. Replace the example's test with this one. It starts the edge at 0 V, with the oscilloscope already waiting. The low limit of the rise time is 1 instead of 0, so that a [missed edge](#missed-edge) fails:

```python
# tests/test_psu_step_response.py (excerpt)
import time  # at the top of the file


def test_psu_step_response(observe, verify, powered_psu, scope) -> None:
    powered_psu.set_voltage(0.0)
    time.sleep(1)  # until your output is at 0 V
    scope.arm()
    powered_psu.set_voltage(5.0)

    wf = scope.capture()
    observe("scope_step", wf)

    rise_us = compute_rise_time_us(wf, v_final=5.0)
    overshoot_v = compute_overshoot_v(wf, v_final=5.0)

    verify("rise_time_us", rise_us, Limit(low=1, high=20, unit="us"))
    verify("overshoot_v", overshoot_v, Limit(low=0, high=0.5, unit="V"))
```

`compute_overshoot_v`, also in the file, returns the highest sample minus 5 V, or 0 if that is negative.

## Result page

Run the test with `pytest`. The example uses mocks; for the real instruments, use `pytest --no-mock-instruments`. `testerkit runs` lists the run's id, and `testerkit show <run id>` prints, among other lines:

```text
Measurements:
  rise_time_us: 11 us [passed]  limit 1 to 20
  overshoot_v: 0.0400275561 V [passed]  limit 0 to 0.5
```

To see the trace, start TesterKit's browser screens with `testerkit serve`. Open `http://localhost:8000/results` and click the run. On the Measurements tab, click "1 capture" beside a number. The Channels tab opens with a preview of the trace. There, a channel is a stored series, here `scope_step`. Click the preview for the plot.

## Missed edge

If the output is still at 5 V, the oscilloscope doesn't trigger, and `read_volts` ends with your library's timeout error. If the trace starts after the edge, all its samples are at 5 V, and the function returns 0:

```text
E       testerkit.execution.verify.LimitFailure: rise_time_us = 0.0 us fails limit 1 ≤ rise_time_us ≤ 20 us
```

The test stops there, so the overshoot isn't judged, but the trace is already saved. Check that the output is at 0 V before `arm()`, and set the trigger so that the trace starts before the edge.

## Trace size

TesterKit sets no maximum number of samples. Each sample takes 8 bytes on disk, so a trace of a million samples takes 8 MB. For a signal that you record for a long time, [stream it](stream-a-signal.md) in parts.

## Related pages

- [Channels](../data/channels.md): where traces are stored.
- [Read channel data](../data/read-channel-data.md): get a stored trace in Python.
- [Bring a driver](../stations/bring-a-driver.md): connect your own driver.
- [Performance limits](../reference/performance-limits.md): measured speeds.
