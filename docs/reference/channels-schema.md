# Channel file

TesterKit saves the samples of a [channel](../data/channels.md), a named signal over time, in [Arrow](https://arrow.apache.org/docs/python/ipc.html) files, a table format that many programs and languages can read. To get samples without opening files, use [the command or the Python function](../data/read-channel-data.md).

## File name

```text
data/channels/2026-12-26/dmm.dc_voltage~0ad485d8_38ac5060.arrow
```

| Part | What it is |
|---|---|
| `data` | the project's [data directory](../data/data-directory.md) |
| `2026-12-26` | the date in UTC |
| `dmm.dc_voltage` | the name of the channel |
| `~0ad485d8` | a code for the instrument, its channel and the pin, which [tells streams of one name apart](../data/channels.md#stream-identity); missing when no wiring is known |
| `38ac5060` | the start of the [session](../data/sessions.md) ID |

A long signal is split into several files. The later ones have a number at the end, such as `_001`. By default, a file is closed after 100 samples or 1 second; [`channels.writer_flush_threshold` and `channels.writer_flush_interval_seconds`](../data/storage-settings.md#channel-settings) change that.

## Columns

One row is one sample.

| Column | Type | What it holds |
|---|---|---|
| `received_at` | time in UTC, microseconds | when TesterKit got the sample |
| `sampled_at` | time in UTC, microseconds | when the instrument took it; empty if not known |
| `value` | depends on the kind | the sample |
| `sample_interval_seconds` | double | seconds between the values of an array; only in files of lists |
| `driver_method` | text | what made the sample: the driver's method, such as `measure_dc_voltage`, the name of a setting, `observe` or `stream` |
| `session_id` | text | the session |
| `sample_offset` | int64 | the position in the signal, from 0 |

The file's metadata has the version of this layout, `schema_version`, and `testerkit.channel_descriptor`, a JSON text with the name, the unit, the instrument, its channel, the pin and the number of the site.

This script reads one file with [PyArrow](https://arrow.apache.org/docs/python/ipc.html), which is installed with TesterKit. Run it in the project folder:

```python
# scripts/read_channel_file.py
from pathlib import Path

import pyarrow as pa

path = sorted(Path("data/channels").glob("*/dmm.dc_voltage*.arrow"))[0]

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
| dict | `value`: a struct with one field for each named value of the record |

A dict sample is a record. It is one [struct](https://arrow.apache.org/docs/python/data.html#struct-arrays) in `value`, so a field can have any name, also the name of another column, such as `session_id`. A record with a new field starts a new file whose struct has one more field, and the files before it don't change. A field that a record left out is null. A field that has only been empty so far has the Arrow type `null`.

This script reads a channel of records, here `psu.status`, whose samples are such as `{"volts": 5.0, "amps": 0.2, "session_id": "A7"}`. Here `session_id` is a field of the record, apart from the column of that name:

```python
# scripts/read_record_file.py
from pathlib import Path

import pyarrow as pa

path = sorted(Path("data/channels").glob("*/psu.status*.arrow"))[0]

with pa.ipc.open_stream(path) as reader:
    table = reader.read_all()

value = table["value"].combine_chunks()
print(value.field("volts").to_pylist())
print(value.field("session_id").to_pylist())
```

```text
[5.0, 5.1]
['A7', 'A7']
```

With [Polars](https://docs.pola.rs/), installed separately, take a field out of the struct with `struct.field`:

```python
# scripts/read_record_file_polars.py
from pathlib import Path

import polars as pl

path = sorted(Path("data/channels").glob("*/psu.status*.arrow"))[0]

df = pl.read_ipc_stream(path)
print(df.select(pl.col("value").struct.field("volts")))
```

```text
shape: (2, 1)
┌───────┐
│ volts │
│ ---   │
│ f64   │
╞═══════╡
│ 5.0   │
│ 5.1   │
└───────┘
```

The first sample fixes the type for the session, with one exception: when the first float arrives in a signal of integers, the files that follow hold `double`. One session can then have `int64` files followed by `double` files.
