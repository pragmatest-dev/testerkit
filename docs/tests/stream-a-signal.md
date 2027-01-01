# Stream a signal

At the end of this page, a test and a script each record a voltage over time, and you watch it on a screen as it grows. The samples go to a [channel](../data/channels.md), a named signal with the time of each sample.

The files are those of a copy of the [`09-instrument-streaming` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/09-instrument-streaming), whose driver for the multimeter, `dmm`, is a mock class that makes up its readings.

You don't need a stream for the plain readings of a station's instruments. TesterKit already records each one, here in the channel `dmm.voltage`. Use a stream for a value you calculate, or to give a signal a name of its own.

## Test recording

```python
# tests/test_rail_drift.py
import time

from testerkit import Limit, channels


def test_rail_drift(dmm, observe, verify) -> None:
    lowest = float("inf")
    channels.declare("v_rail_drift", unit="V")
    with channels.stream("v_rail_drift") as recording:
        observe("v_rail_drift", recording)
        for _ in range(50):  # about 5 seconds
            volts = dmm.measure_voltage()
            recording.write(volts)
            lowest = min(lowest, volts)
            time.sleep(0.1)
    verify("v_rail_lowest", lowest, Limit(low=3.2, high=3.4, unit="V"))
```

- `channels.declare` sets the unit. Call it before the first sample.
- `channels.stream` opens the recording, and `recording.write` adds one sample.
- `observe` links the recording to the test: the link covers the samples of this test, or of this vector of a loop, not the whole channel. Without it, the **Channels** tab of the [run's page](../operator-ui/run-page.md) still lists the signal, but nothing says which test recorded it.
- `verify` judges a number worked out from the samples. A stream itself has no limit.

If an error stops the test inside the `with` block, the samples written so far are saved.

Run it from the project folder with `python -m pytest tests/test_rail_drift.py`; plain `pytest` doesn't find this example's `drivers` folder. `testerkit show <run id>` then prints, among other lines:

```text
Measurements:
  v_rail_lowest: 3.29542146 V [passed]  limit 3.2 to 3.4
```

**Don't stream a reading under the name TesterKit already uses for it,** such as `dmm.voltage`. Reading that channel back would give every value twice.

For one sample at a time, the `stream` fixture is shorter: `stream("v_rail_drift", volts)`.

A sample can also be a record, such as `{"volts": 3.3, "amps": 0.1}`. [Every field is saved](../data/channels.md#record-fields), also one that a later sample adds.

## Script recording

A script without a test connects to the station itself:

```python
# scripts/record_rail.py
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # finds drivers/

from testerkit import channels, connect

with connect("bench_01") as station:
    dmm = station.instrument("dmm")
    channels.declare("v_rail_bench", unit="V")
    with channels.stream("v_rail_bench") as recording:
        for _ in range(600):  # about a minute
            recording.write(dmm.measure_voltage())
            time.sleep(0.1)
```

`bench_01` is the example's station file, `stations/bench_01.yaml`. The name `v_rail_bench` keeps this recording apart from the other readings of `dmm`. Start the script from the project folder:

```bash
python scripts/record_rail.py
```

The samples belong to a [bench session](../runs/bench-sessions.md), the time the script is connected. There is no run and no outcome.

## Live view

While the script records, start the screens in a second terminal, from the same folder:

```bash
testerkit serve
```

Open `http://localhost:8000/channels/v_rail_bench`. The chart grows as samples arrive. The channel appears after its first sample, also in the list under **Channels**.

Every recording with this name is added to the same channel, so the chart also shows earlier ones. **Since** and **Until** narrow it.

## Crash loss

Samples are written to disk in groups: every 100 samples, or after one second if that comes first. If the program is killed, the last group can be lost. After Ctrl-C nothing is lost, because Python leaves the `with` block and the rest is written. Keep to a `for` loop, as here: on Python 3.13, an interruption can skip the end of a `with` block in a function that has a `while` loop.

To lose less, write smaller groups more often:

```yaml
# testerkit.yaml
name: 09-instrument-streaming
data_dir: data
default_station: bench_01

channels:
  writer_flush_threshold: 10    # samples
  writer_flush_interval_seconds: 0.2    # seconds
```

Only the `channels` lines are new. The disk is then written to more often. They apply to tests and to scripts that connect to a station.

## Related pages

- [Read channel data](../data/read-channel-data.md): get the samples back, or follow them from a script.
- [Channels screen](../operator-ui/channels.md): the chart and its filters.
- [Capture a waveform](capture-a-waveform.md): save a trace that an instrument recorded by itself.
