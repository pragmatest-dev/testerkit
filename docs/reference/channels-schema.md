# Channel file

TesterKit saves the samples of a [channel](../data/channels.md), a named signal over time, in [Arrow](https://arrow.apache.org/docs/python/ipc.html) files, a table format that many programs and languages can read. To get samples without opening files, use [the command or the Python function](../data/read-channel-data.md).

## File name

```text
data/channels/2026-12-26/dmm.dc_voltage~0ad485d8_38ac5060-9c1b7e22_0.arrow
```

| Part | What it is |
|---|---|
| `data` | the project's [data directory](../data/data-directory.md) |
| `2026-12-26` | the date in UTC |
| `dmm.dc_voltage` | the name of the channel |
| `~0ad485d8` | a code for the instrument, its channel and the pin, which [tells streams of one name apart](../data/channels.md#stream-identity); missing when no wiring is known |
| `38ac5060` | the start of the [session](../data/sessions.md) ID |
| `9c1b7e22` | the start of the writer's ID. A writer is one process that records, so several of one session never share a file |
| `0` | the number of the file, counted from 0 |

Each writer has one file for a signal and a day, and adds the samples to it while it records. By default they are written after 100 samples or 1 second; [`channels.writer_flush_threshold` and `channels.writer_flush_interval_seconds`](../data/storage-settings.md#channel-settings) change that.

The file ends when the recording is closed. The next number, `_1`, `_2` and so on, starts a new file:

- before the first sample after the date in UTC changes, in the folder of the new date
- when floats follow integers
- when a record gets a new field
- after a write that failed, for example on a full disk
- when the same writer records the signal again after closing it

## Columns

One row is one sample.

| Column | Type | What it holds |
|---|---|---|
| `received_at` | time in UTC, microseconds | when TesterKit got the sample |
| `sampled_at` | time in UTC, microseconds | when the instrument took it; empty if not known |
| `value` | depends on the kind | the sample |
| `sample_interval_seconds` | double | seconds between the values of an array. A record can use this name for its own data |
| `driver_method` | text | what made the sample, `observe` or `stream`; samples of earlier versions also name a driver's method, such as `measure_dc_voltage`, or a setting |
| `session_id` | text | the session |
| `sample_offset` | int64 | the position in the signal, counted from 0 by each writer |

The file's metadata has the version of this layout, `schema_version`, the writer's whole ID, `testerkit.writer_key`, the process that writes the file, `testerkit.process`, and `testerkit.channel_descriptor`, a JSON text with the name, the unit, the instrument, its channel, the pin and the number of the site.

This script reads one file with [PyArrow](https://arrow.apache.org/docs/python/ipc.html), which is installed with TesterKit. It is for the file of a recording that has ended: in one that is still being written, or that a program left when it was killed, the last part can be incomplete, and `read_all` then fails. [`channels.query`](python-channels-files.md) reads those too. Run it in the project folder:

```python
# scripts/read_channel_file.py
from pathlib import Path

import pyarrow as pa

# The first file of the earliest day: by date, then by file number (`_10` comes after `_2`).
files = Path("data/channels").glob("*/dmm.dc_voltage*-*_*.arrow")
path = min(files, key=lambda p: (p.parent.name, int(p.stem.rsplit("_", 1)[1])))

with pa.ipc.open_stream(path) as reader:
    table = reader.read_all()

for row in table.slice(0, 2).to_pylist():
    print(row["sample_offset"], row["value"], row["driver_method"])
```

```text
0 3.31 measure_dc_voltage
1 3.31 measure_dc_voltage
```

## Kinds

The [kind](../data/channels.md#sample-kinds) of the signal decides the type of `value`:

| Kind | Column |
|---|---|
| number | `value`: double or int64 |
| bool | `value`: bool |
| text | `value`: string |
| list | `value`: a list of one of these types, and `sample_interval_seconds` |
| dict | one column per field, including fields named `value` or `sample_interval_seconds` |

A record with a new field starts a new file with one more column, and the files before it don't change. A field that a record left out is null. A field that has only been empty so far has the Arrow type `null`.

The first sample fixes the type for the session, with one exception: when the first float arrives in a signal of integers, the files that follow hold `double`. One session can then have `int64` files followed by `double` files.
