# Read channel data

Get a recorded signal back as a chart or a table, or follow it while it is measured. You need a project with a [channel](channels.md), a named signal over time.

The [`09-instrument-streaming` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/09-instrument-streaming) makes one, with a class that stands in for the multimeter. Run its script in the example's folder. It records `dmm.voltage` for 60 seconds:

```bash
python scripts/live_dmm_monitor.py
```

## Screen

Start the operator UI in the same folder and open the address that the command prints:

```bash
testerkit serve
```

**Channels** lists each signal with its latest value, its type and its instrument. Click one to see its chart and its samples. The chart grows while samples arrive. For the signals of one run, open the run under **Results** and choose its **Channels** tab.

## Command

`testerkit channels` prints the samples of one signal:

```bash
testerkit channels dmm.voltage --instrument-role dmm --last-n 3
```

```text
received_at               value       session_id
------------------------  ----------  ------------------------------------
2026-12-25T22:38:04-0700  3.34659196  c7ef9442-f85c-4415-b436-774b54120872
2026-12-25T22:38:04-0700  3.35086659  c7ef9442-f85c-4415-b436-774b54120872
2026-12-25T22:38:04-0700  3.35086222  c7ef9442-f85c-4415-b436-774b54120872
```

`--instrument-role dmm` selects the readings that TesterKit recorded from the multimeter, as explained below.

## Saved samples

`channels.query` returns the saved samples as an [Arrow table](https://arrow.apache.org/docs/python/generated/pyarrow.Table.html). Run the Python code on this page in the project folder:

```python
import testerkit.channels as channels

table = channels.query("dmm.voltage", instrument_role="dmm", last_n=3)
for row in table.to_pylist():
    print(row["received_at"].time(), round(row["value"], 3))
```

```text
20:37:01.914446 3.321
20:37:01.935518 3.335
20:37:01.956483 3.329
```

`instrument_role="dmm"` selects the readings that TesterKit recorded from the multimeter. The example's script also writes each reading to `dmm.voltage` itself, as a [second stream](channels.md#stream-identity). Without the filter you get both, and each reading twice. The times are in the computer's local time.

| Argument | What you get |
|---|---|
| `last_n` | the latest samples. Today it can return too few, or the first samples of a group that was saved at once; check `received_at`, or read a time range |
| `start`, `end` | the samples between two times, given as `datetime` values with a time zone; one without is read as UTC |
| `session_id` | the samples of one [session](sessions.md); without it, those of all sessions |
| `instrument_role`, `instrument_channel`, `uut_pin`, `site` | one stream of the name |
| `kind` | one kind of value, such as `"number"` |
| `max_points` | fewer samples for a chart, with the peaks kept |

A name that has no samples gives an empty table. A name that holds numbers in one session and text in another gives an error that asks for `kind`.

## Latest value

For a display that shows the present value, `channels.latest` calls your function when a newer sample arrives. If your function is slow, it gets the newest sample next and skips those in between:

```python
import time

import testerkit.channels as channels


def show(sample):
    print(sample.received_at, sample.value)


stop = channels.latest("dmm.voltage", show, instrument_role="dmm")
time.sleep(30)
stop()
```

It starts with the next sample, so nothing is printed while nobody measures. Start it in one terminal and the measuring script in another. For the last saved value, use `channels.query` with `last_n=1`.

## Live updates

`channels.live` passes on the samples in batches. `max_hz` limits how often your function is called:

```python
# follow_dmm.py
import json
import time

import testerkit.channels as channels


def on_batch(batch):
    newest = json.loads(batch.column("value")[-1].as_py())
    print(f"{batch.num_rows} samples, newest {newest:.3f} V")


stop = channels.live("dmm.voltage", on_batch, max_hz=2, instrument_role="dmm")
time.sleep(30)
stop()
```

While the measuring script runs, it prints:

```text
3 samples, newest 3.294 V
30 samples, newest 3.304 V
26 samples, newest 3.311 V
```

Live values arrive as JSON text, so the example decodes them with `json.loads`.

With `max_hz`, samples wait for the next one to arrive. When the signal stops, the samples of the last interval are not delivered. Leave `max_hz` out if you need each one, or read the end with `channels.query`.

To start with the recent past, use `channels.window` with `duration=30`: the first batch has the last 30 seconds, and the live samples follow.

## Related pages

- [Channels and files](../reference/python-channels-files.md): every argument.
- [Channels screen](../operator-ui/channels.md): the filters and the chart.
