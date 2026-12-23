# Live streams

A stream records a value again and again while a test runs, with the time of each sample. Use it for a soak, a slow drift, or anything you want to watch on a screen while it happens.

If you only check at the end of an eight-hour soak, a rail that dipped for a second in hour three looks perfect. A stream shows when it happened, and what the chamber was doing.

When the instrument records by itself and hands you the whole trace, that's a [waveform](waveforms.md). For a value every few minutes, a [reading](record-a-value.md) is enough.

## Record while you test

```python
# tests/test_soak.py
import time

from testerkit import channels


def test_soak(powered, dmm, observe, verify, minutes=60):
    end = time.monotonic() + minutes * 60
    lowest = 99.0
    channels.declare("v_rail_soak", unit="V")
    with channels.stream("v_rail_soak") as rec:
        observe("v_rail_soak", rec)
        while time.monotonic() < end:
            volts = dmm.measure_dc_voltage()
            rec.write(volts)
            lowest = min(lowest, volts)
            time.sleep(0.1)
    verify("v_rail_lowest", lowest, limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

- **`v_rail_soak`** is the name of the **channel**, where TesterKit keeps the samples of one signal over time.
- **`rec.write`** adds one sample.
- **`observe`** links the recording to this test, so you find it from the run. Without that line the samples are saved, but the test doesn't mention them.
- **`verify`** judges what you worked out. A stream has no limit.

One dip to 1.0 V in 25,000 samples:

```text
E   testerkit.execution.verify.LimitFailure: v_rail_lowest = 1.0 V fails limit 3.2 ≤ v_rail_lowest ≤ 3.4 V
```

To stop at the first bad sample, and not after eight hours, call `verify` inside the loop when `volts` is out of range.

## Look at it

Open **Channels** in the operator UI and choose `v_rail_soak`. It grows while the test runs.

Above 20,000 rows the plot is thinned: for each strip of the screen it keeps the first, last, lowest and highest sample, so a spike still shows. The saved data isn't touched. [Read channel data](../analyze-results/read-channel-data.md) gets every sample. You can change the number with `display_max_points` under `channels` in `testerkit.yaml`.

**A slow screen can miss samples. The saved data doesn't.** Each viewer has room for 10,000 waiting samples. If it falls further behind, the oldest are dropped for that viewer only.

## What a crash can lose

Samples are written to disk every 100 samples or every second, whichever comes first. So:

| What happened | Samples | The run |
|---|---|---|
| Ctrl-C | All saved | `terminated` |
| The program was killed, about 20 samples a second | All 80 saved | `aborted` |
| The program was killed, about 600 samples a second | 3025 of 3053 saved | `aborted` |

To lose less, lower `writer_flush_threshold` (samples) or `writer_flush_interval` (seconds) under `channels` in `testerkit.yaml`. The disk is then written to more often.

## Run it overnight

- **Turn things off in a fixture,** as `powered` does in [Write a test](write-a-test.md#turn-the-board-off-whatever-happens). After Ctrl-C its cleanup runs. After a kill or a power cut nothing runs, so a chamber or supply that mustn't stay on needs its own cut-out.
- **Record the chamber too.** If the rail drifts, the first question is whether the temperature did.
- **Raise an error when the chamber leaves its range.** The unit isn't bad, and the night can stop there.
- **Keep the computer awake.** The soak runs in the program you started.
- **Try it with `minutes` set to 1 first,** all the way through. The mistake you don't want to find in the morning is in the last line.

## Good to know

- **A station instrument is recorded already.** Each call such as `dmm.measure_dc_voltage()` also adds a sample to a channel named `dmm.dc_voltage`. Write your own stream when you want another name, or a value you worked out.
- **`stream("v_rail", volts)` is the short form,** one sample per call. `observe` on what it returns links to that one sample. To link the whole recording, use the `with` form.
- **Use a station for long runs.** Without one, a run that saves nothing for 15 minutes is listed as aborted while it's still going. It's put right when the run ends.
- **Every run that uses a name adds to the same channel.** On the Channels page you see them together; from a run you see only that run's.

To follow a stream from a script, or read it back, see [Read channel data](../analyze-results/read-channel-data.md).

OPEN: a power cut wasn't tested. The table shows a killed program, where the computer keeps running.
