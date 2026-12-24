# Read channel data

A channel holds a value that was recorded over time, with the time of each sample. This page shows how to look at one, get it into Python or a spreadsheet, and follow it while a test runs.

To record one, see [Live streams](../build-tests/live-streams.md). For the single numbers a test judged, see [Find and read a run](find-and-read-a-run.md).

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter. The meter was simulated. The screen was not opened again.

The example is a three-second soak. `v_rail_soak` holds 50 samples of a 3.3 V rail, with one dip to 3.02 V.

## Look at it on the screen

Run `testerkit serve` and open **Channels**. The list shows each channel with its latest value. Click `v_rail_soak`.

The chart shows every run that recorded this channel. To compare runs, switch the axis from **Time** to **Offset**: each recording then starts at zero, so they lie on top of each other. **Since** and **Until** narrow the dates, and the table below the chart has the samples, newest first.

There's no command for channels. In a terminal, use Python.

## Get the samples of one run

A run and its samples share a **session**: one start of `pytest`. Find the run, then ask for the samples of its session:

```python
# read_soak.py
from testerkit import channels
from testerkit.queries import RunsQuery

run = RunsQuery().list_recent(serial="PB-0001", limit=1)[0]
table = channels.query("v_rail_soak", session_id=run.session_id)

print(table.num_rows, "samples")
for row in table.to_pylist():
    if row["value"] < 3.2:
        print(row["received_at"], row["value"])
```

```text
50 samples
2026-12-23 03:22:52.059618-07:00 3.02
```

Run it in the project folder, so it finds the project's data.

| Column | What it is |
|---|---|
| `value` | The sample |
| `received_at` | When TesterKit got it, by this computer's clock |
| `sampled_at` | When the instrument took it, if the driver says so. Otherwise empty |
| `session_id` | Which session it belongs to |

## Ask for less

| You want | Add |
|---|---|
| One run | `session_id=run.session_id` |
| One of several units tested at once | `site="left"`, the site's name in the fixture file. The boards share a session, so `session_id` alone gives you all of them |
| One wire, if a channel was read through several | `uut_pin="VOUT"`, `instrument_role=` or `instrument_channel=` |
| A period | `start=` and `end=`, as Python `datetime` values with a time zone |
| A small set to plot | `max_points=500` |

`max_points` keeps the lowest and highest sample of each stretch, so the dip is still there. Don't calculate an average from what it returns.

Leave all of them out, and you get every sample ever recorded under that name.

## Put it in a spreadsheet

What you get back is an [Arrow table](https://arrow.apache.org/docs/python/data.html#tables), which can write CSV itself:

```python
import pyarrow.csv

pyarrow.csv.write_csv(table, "soak.csv")
```

If you use pandas, install it (`pip install pandas`) and call `table.to_pandas()`.

## Follow it while the test runs

Run this in a second terminal. `latest` calls your function with each new value:

```python
# follow_soak.py
import time

from testerkit import channels

stop = channels.latest("v_rail_soak", lambda sample: print(sample.value))
try:
    time.sleep(60)
finally:
    stop()
```

It runs in the background, so the script has to stay alive, here for a minute. A script that is too slow misses samples. The saved data has them all, so judge a unit on that.

To draw a chart, use `channels.window("v_rail_soak", callback, duration=30)`: first the last 30 seconds, then everything new.

## Read the files yourself

You can read them without TesterKit, also years from now. They are [Arrow stream files](https://arrow.apache.org/docs/python/ipc.html#using-streams), in a folder for each day:

```text
data/channels/2026-12-23/v_rail_soak_7b67201b.arrow
```

The end of the name is the start of the session ID. A long recording is split over several files:

```python
from pathlib import Path

import pyarrow as pa

files = Path("data/channels").glob("*/v_rail_soak_*.arrow")
table = pa.concat_tables(pa.ipc.open_stream(f).read_all() for f in files)
table = table.sort_by("received_at")
```

## Good to know

- **A misspelled channel name gives an empty table, not an error.** Check `num_rows` before you decide that nothing was recorded.
- **Each board has a file of its own when you test several at once,** and so has each wire. The name then has a mark after the channel, as in `v_rail_soak~b8fa661d_3ffc4c10.arrow`. The pattern in the script above doesn't find those.
- **A station's instrument is recorded without asking.** `dmm.dc_voltage` is the channel of every voltage the `dmm` read.
- **The folder's date is in UTC,** so an evening run can be in tomorrow's folder.
- **The Session column on the screen is in UTC,** while the times beside it are local.

Every argument is in the [API reference](../reference/runtime/api.md).

WAITS: a fix for `last_n`. `channels.query(name, last_n=10)` returns 5 samples, so this page doesn't mention it. See the findings.
