# Channel Storage Schema

Each TesterKit channel produces one or more **Arrow IPC stream files** (`.arrow` extension). These are standard Apache Arrow IPC format files — PyArrow reads them directly without TesterKit, and DuckDB, pandas, and Polars read the resulting Arrow table.

## File layout

```text
<data_dir>/channels/{date}/
├── {channel_id}_{session8}.arrow          # First segment for this channel + session
├── {channel_id}_{session8}_001.arrow      # Rotation: written when the segment reaches the flush threshold or the idle timer fires
├── {channel_id}_{session8}_002.arrow      # Further rotations as data accumulates
├── {channel_id}~{wiring}_{session8}.arrow # Same channel read through a wired connection
└── ...
```

`{date}` is the UTC date of the first write to the channel (`YYYY-MM-DD`). `{session8}` is the first eight hex characters of the session UUID. Each channel gets its own file tree — two channels from the same session land in two separate files. A channel read through an instrument (`instrument_role`) or a fixture connection (`instrument_channel`, `uut_pin`) gets `~{wiring}` after its name: eight hex characters that identify that wiring. Reading `v_sense` through the DMM at TP1 and then at TP2 writes two file trees, `v_sense~1a2b3c4d_…` and `v_sense~5e6f7a8b_…`; each file's `testerkit.channel_descriptor` metadata names its instrument role, instrument channel and UUT pin. In a multi-site run the producing site is one more input to those eight characters, so two sites writing the same name and wiring write two file trees; outside a multi-site run the characters are those of the three fields alone. A channel written with none of the three, outside a multi-site run, has no `~{wiring}` part.

**Segment rotation.** Instead of a single growing file, the store writes a new segment file each time the buffered sample count reaches the flush threshold, or `writer_flush_interval` seconds (default 1.0) after the first unflushed batch, whichever comes first. A slow channel therefore produces about one segment per second, not one per flush-threshold samples. Closed segments are immediately readable by any Arrow-capable reader; the in-progress segment becomes readable once it is flushed and closed. This means a long-running session produces several numbered segments per channel; all are needed for a complete picture.

## Arrow IPC format

Each `.arrow` file is an Arrow IPC **stream** (not a random-access file). Open it with `pyarrow.ipc.open_stream`:

```python
import pyarrow.ipc as ipc
import pyarrow as pa

reader = ipc.open_stream(pa.OSFile("data/channels/2026-06-01/psu.voltage_a1b2c3d4.arrow", "rb"))
table = reader.read_all()
print(table.schema)
print(table)
```

To query several segments with SQL, read them with PyArrow and register the table with DuckDB:

```python
import glob
import duckdb
import pyarrow as pa
import pyarrow.ipc as ipc

paths = sorted(glob.glob("data/channels/2026-06-01/psu.voltage_a1b2c3d4*.arrow"))
voltage = pa.concat_tables([ipc.open_stream(pa.OSFile(p, "rb")).read_all() for p in paths])

con = duckdb.connect()
con.register("voltage", voltage)
print(con.sql("SELECT * FROM voltage ORDER BY received_at"))
```

## Common columns (all channel shapes)

Every channel file carries these columns regardless of value type:

| Column | Arrow type | Description |
|--------|-----------|-------------|
| `received_at` | `timestamp[us, UTC]` | When the system received the sample (always set; never null) |
| `sampled_at` | `timestamp[us, UTC]` (nullable) | When the instrument captured the value at the source. Null if the driver does not provide a hardware timestamp |
| `source_method` | `utf8` | How the sample was captured — the driver method name for instrument reads observed by the harness (e.g. `"measure"`, `"get_waveform"`); `"observe"` for `Context.observe`; `"stream"` for `testerkit.channels.write` and `stream` |
| `session_id` | `utf8` | Session UUID — groups all channels captured in one session (a session can exist with no run) |
| `sample_offset` | `int64` | Monotonically increasing per-stream position within a session, from 0 and contiguous; a stream is a channel name plus its wiring (`instrument_role`, `instrument_channel`, `uut_pin`) and, in a multi-site run, its site. Within one stream, use `(session_id, sample_offset)` to deduplicate when stitching live and at-rest data |

## Scalar channels

A scalar channel stores one numeric, boolean, or string value per row. The `value` column type matches the Python type of the first write (a numpy scalar counts as the Python type it holds; a `write_many` of ints and floats is `float64`):

| First-write Python type | `value` Arrow type |
|------------------------|---------------------|
| `float` | `float64` |
| `int` | `int64` |
| `bool` | `bool` |
| `str` | `utf8` |

Full column set for a scalar channel:

| Column | Arrow type | Description |
|--------|-----------|-------------|
| `received_at` | `timestamp[us, UTC]` | System receipt time |
| `sampled_at` | `timestamp[us, UTC]` (nullable) | Hardware sampling time |
| `value` | Inferred from first write | The measured or set value |
| `source_method` | `utf8` | Capture method |
| `session_id` | `utf8` | Session UUID |
| `sample_offset` | `int64` | Monotonic write position |

## Array channels

An array channel stores one waveform (a sequence of values) per row. Scope acquisitions, DAQ block reads, and any Python `list` or `numpy.ndarray` write produce array-shape rows.

| Column | Arrow type | Description |
|--------|-----------|-------------|
| `received_at` | `timestamp[us, UTC]` | System receipt time |
| `sampled_at` | `timestamp[us, UTC]` (nullable) | Hardware sampling time |
| `value` | `list<leaf>` — leaf inferred from values | The waveform payload. Leaf type follows the same rules as scalar: `float64`, `int64`, `bool`, or `utf8`, from all the elements of the first write (ints with floats are `float64`) |
| `sample_interval` | `float64` | Time between consecutive samples within one `value` (seconds). Use this with `sampled_at` to reconstruct the sample timeline |
| `source_method` | `utf8` | Capture method |
| `session_id` | `utf8` | Session UUID |
| `sample_offset` | `int64` | Monotonic write position |

## Struct channels

A dict write produces a struct-shape channel. Each top-level key in the dict becomes its own Arrow column, with the type inferred from its first value.

## Schema inference

The Arrow schema for each channel is fixed on the **first write** to that channel in a session. Subsequent writes must match the inferred shape and type — a mismatch within a session raises `ValueError`. The one conversion is an int written to a `float64` column, stored as a float when `float64` holds it exactly and refused otherwise. An int outside the 64-bit range and a list mixing text, booleans and numbers are refused too. When a value read from an instrument cannot be stored, the driver call still returns it and TesterKit warns once per channel and reason. The schema is embedded in the IPC file's stream header, so readers see the correct types without any additional metadata lookup.

## Reading across sessions

Each session fixes its own type, so sessions of one channel can differ. Readers group types into five kinds and can read one with `kind`:

| `kind` | Value types |
|---|---|
| `number` | `scalar:int`, `scalar:float` |
| `bool` | `scalar:bool` |
| `text` | `scalar:str` |
| `array` | every `array:*` |
| `record` | `struct` |

A query that covers them returns `float64` for int with float, when every int is exact. Any other mix (text with numbers, booleans with numbers, single values with arrays) raises `ValueError` naming each type and a session that wrote it; pass `kind` to read one kind, or `session_id` to read one session. Over HTTP the same message comes back with status 409, and as a tool error over MCP.

## Schema metadata

Each Arrow file carries two keys in the stream-level schema metadata:

| Key | Description |
|-----|-------------|
| `testerkit.channel_descriptor` | JSON-encoded channel descriptor — the full channel identity, including channel ID, value type, unit, instrument role, `instrument_resource_name`, `instrument_channel`, `uut_pin`, session ID, hostname, first-seen timestamp, and a user attributes bag. Read this to reconstruct channel identity without scanning rows. |
| `schema_version` | Channel IPC format version (`"0.2"`). Bump when the at-rest column shape changes in a breaking way. |

Read metadata in Python:

```python
import pyarrow.ipc as ipc
import pyarrow as pa

reader = ipc.open_stream(pa.OSFile("psu.voltage_a1b2c3d4.arrow", "rb"))
meta = reader.schema.metadata
print(meta[b"schema_version"])          # b"0.2"
print(meta[b"testerkit.channel_descriptor"])  # JSON blob with channel identity
```

## Querying across sessions

To query all segments for a channel across sessions, glob all matching files and concatenate. The pattern `psu.voltage_*.arrow` also matches other channels that share the prefix, such as `psu.voltage_setpoint_*`; the regular expression in the example keeps only `psu.voltage` segments (`{session8}` followed by an optional `_NNN` rotation suffix):

```python
import re
import pyarrow as pa
import pyarrow.ipc as ipc
from pathlib import Path

segment = re.compile(r"psu\.voltage(~[0-9a-f]{8})?_[0-9a-f]{8}(_\d+)?\.arrow")

tables = []
channels_dir = Path("data/channels")
for seg in sorted([*channels_dir.glob("*/psu.voltage_*.arrow"), *channels_dir.glob("*/psu.voltage~*.arrow")]):
    if not segment.fullmatch(seg.name):
        continue  # e.g. psu.voltage_setpoint_*
    try:
        tables.append(ipc.open_stream(pa.OSFile(str(seg), "rb")).read_all())
    except pa.ArrowInvalid:
        pass  # Torn segment (in-progress) — skip
if tables:
    result = pa.concat_tables(tables, promote_options="permissive")
```

Leave out `(~[0-9a-f]{8})?` to read only the channel's files with no wiring.

Register the concatenated table with DuckDB to query it with SQL:

```python
import duckdb

con = duckdb.connect()
con.register("voltage", result)
print(con.sql("SELECT * FROM voltage ORDER BY received_at"))
```

## See also

- [Parquet Storage Schema](parquet-schema.md) — the run / step / vector / measurement at-rest format
- [Query API](query-api.md) — how to query channel data through TesterKit
- [One name, several wirings](../../how-to/data/querying-channels.md#one-name-several-wirings) — querying a name read through more than one connection
