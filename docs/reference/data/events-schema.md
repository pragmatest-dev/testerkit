# Event Log Storage Schema

Every TesterKit event — session start, a measurement, a dialog response — lands in the **event log** as one row in an **Arrow IPC stream file** (`.arrow` extension). These are standard Apache Arrow IPC format files, so any Arrow reader opens them without TesterKit: read them with PyArrow, then hand the table to pandas, Polars or DuckDB (as below).

This page covers the on-disk layout, the envelope columns every event row carries, and the version stamp. For what each event type carries inside its payload, see [Event types](event-types.md).

## On-disk layout

```text
<data_dir>/events/{date}/
├── {session_id}-{pid}.arrow           # First segment for this writer
├── {session_id}-{pid}_0001.arrow      # Rotation: written once the segment reaches about 10,000 events
├── {session_id}-{pid}_0002.arrow      # Further rotations as the session runs long
└── ...
```

`{date}` is the UTC date (`YYYY-MM-DD`) when the process first wrote an event for the session; every segment of that process stays in the same date folder. `{session_id}` is the session UUID; `{pid}` is the OS process ID of the writer. A session with one process — a single `pytest` invocation — produces one filename stem. A multi-process session, such as an orchestrator plus per-site worker processes on a multi-UUT run, produces one file per process, all under the same session. Each process takes its own date, so a session whose workers start after UTC midnight spans two date folders — glob across dates when you read a whole session. No two processes ever write the same file.

**Segment rotation.** Instead of one file growing without bound, a writer closes the current segment and opens a new numbered one once the segment has accumulated about 10,000 events. Rotation is checked after each flush, so a segment can run over 10,000 by up to one flush batch. A closed segment carries a valid Arrow end-of-stream and is immediately readable. Reading a session's complete event history means reading every segment for every writer PID under that session — not just the first file.

## Arrow IPC format

Each `.arrow` file is an Arrow IPC **stream** (not a random-access file). Open it with `pyarrow.ipc.open_stream`:

```python
import pyarrow.ipc as ipc
import pyarrow as pa

reader = ipc.open_stream(
    pa.OSFile("data/events/2026-06-01/3f6b1a2c-0d4e-4f8a-b2c7-1e3d5a7f9b0e-83421.arrow", "rb")
)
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

paths = sorted(glob.glob("data/events/2026-06-01/3f6b1a2c-0d4e-4f8a-b2c7-1e3d5a7f9b0e-*.arrow"))
events = pa.concat_tables([ipc.open_stream(pa.OSFile(p, "rb")).read_all() for p in paths])

con = duckdb.connect()
con.register("events", events)
print(con.sql("""
    SELECT session_id, writer_key, event_offset, event_type
    FROM events
    ORDER BY session_id, writer_key, event_offset
"""))
```

## Envelope columns

Every event row — regardless of `event_type` — carries this fixed set of columns:

| Column | Arrow type | Description |
|--------|-----------|-------------|
| `id` | `utf8` | Event UUID. Unique across the whole log |
| `event_type` | `utf8` | Discriminator string, e.g. `"session.started"`, `"test.measurement"`. Full catalog: [Event types](event-types.md) |
| `occurred_at` | `timestamp[us, UTC]` | When the event happened, stamped by the code that raised it |
| `received_at` | `timestamp[us, UTC]` | When the event log accepted it for writing |
| `session_id` | `utf8` | Session UUID this event belongs to |
| `run_id` | `utf8` (nullable) | Run UUID, if the event is scoped to a run. Null for any event emitted outside a run; `session.started` and `session.ended` are refused a `run_id` |
| `writer_key` | `utf8` | UUID of the writer that emitted this event — one per writer instance, which is usually one per process per session. Concurrent processes writing the same session never share a `writer_key` |
| `event_offset` | `int64` | This writer's emit position, starting at 0 and increasing by one per event. Combined with `writer_key`, gives the true emit order for one process, independent of how batches later land on disk |
| `json` | `utf8` | The full event payload — every field of the typed event class — as a JSON object. This is the lossless record; nothing is dropped here even when a field is also promoted to its own column below |

To recover one event's full, typed payload, parse its `json` column:

```python
from pydantic import TypeAdapter
from testerkit.data.events import Event

event = TypeAdapter(Event).validate_json(row["json"])   # picks the subclass by event_type
```

### Promoted identifier and name columns

Every event row also carries a fixed set of `utf8` columns promoted out of the JSON payload, so a query can filter on them directly instead of unpacking `json` first. A column is null on any event type whose payload doesn't define that field — the value, when present, also still lives inside `json`.

| Column | Carries |
|--------|---------|
| `file_id`, `dialog_id`, `channel_id` | Pairing IDs — an "opened" event and its matching "closed"/"responded" event share the same value |
| `uut_serial_number`, `station_hostname` | The identifiers an operator actually filters by |
| `step_path`, `fixture_definition`, `operator_id`, `station_definition` | Other identifiers used to scope a query |
| `definition`, `resource_name`, `step_target` | Instrument definition and resource name, and the step's target |
| `step_name`, `measurement_name`, `name` | Human-readable names |
| `role`, `instrument_role` | Instrument role — each event type carries one or the other (`role` on fixture and reservation events, `instrument_role` on measurement, channel and set/configure events); filter on both |
| `outcome`, `reason`, `format`, `dialog_type`, `response_type` | Small enums used in routine filters |

## Ordering

Events from one writer land in `event_offset` order, but a session with multiple writers — an orchestrator plus workers — interleaves multiple offset sequences. Sort by `(session_id, writer_key, event_offset)` to reconstruct each writer's true emit order. Sort by `received_at` to reconstruct arrival order across writers.

## Version stamping

Each `.arrow` file carries two keys in its Arrow schema metadata:

| Key | Description |
|-----|-------------|
| `schema_version` | Version of the envelope — the column layout described above. Current: `"0.2"` |
| `event_catalog_version` | Version of the event payload catalog — the set of `event_type` values and what each carries inside `json`. Current: `"0.2"` |

These two version numbers move independently. A new event type, or a new field on an existing event type, is a catalog change — it rides inside `json`, additive — not an envelope change. The envelope only changes when the column layout itself changes.

Read both stamps in Python:

```python
import pyarrow.ipc as ipc
import pyarrow as pa

reader = ipc.open_stream(
    pa.OSFile("3f6b1a2c-0d4e-4f8a-b2c7-1e3d5a7f9b0e-83421.arrow", "rb")
)
meta = reader.schema.metadata
print(meta[b"schema_version"])           # b"0.2"
print(meta[b"event_catalog_version"])    # b"0.2"
```

Both stamps are checked when a file is ingested. A file whose stamp is absent, or older than and unknown to this TesterKit, is quarantined: skipped and recorded as such, so one bad file never stalls ingestion of the good ones. A file stamped with a *newer* version than this TesterKit knows is left out of the ingest record, so a newer TesterKit can ingest it later. Regenerate an unstamped file if you need its events read.

## See also

- [Event types](event-types.md) — every `event_type`, its fields, and defaults
- [Event log concept](../../concepts/data/event-log.md) — why event sourcing, and how the log is consumed
- [Channels schema](channels-schema.md) — the sibling Arrow IPC format for streaming numeric channels
- [Files schema](files-schema.md) — the sibling blob + sidecar format for file artifacts
- [Query API](query-api.md) — how to query events through TesterKit instead of reading files directly
