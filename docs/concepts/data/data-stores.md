# The TesterKit data stores

TesterKit uses four complementary data stores, each optimized for a different access pattern. Together they provide a complete picture of test activity.

## Overview

| Store | Data | Format |
|-------|------|--------|
| **EventStore** | Typed events (sessions, measurements, diagnostics) — the source of truth | Arrow files (DuckDB-queryable) |
| **ChannelStore** | Time-series instrument data (waveforms, readings) | Arrow segments |
| **FileStore** | Captured artifacts — images, video, vendor capture files (`file://`) | files + index |
| **RunStore** | Flat test results — run, step and vector rows with measurements nested | Parquet files |

## EventStore — Source of Truth

The event log captures every significant action as a typed event. It is the canonical record of what happened.

- **Write path:** events are buffered and streamed into the DuckDB-backed event log (see [flight-streaming](flight-streaming.md) for the cross-process detail).
- **Read path:** SQL queries, or direct reads of the Arrow files.
- **Storage:** `<data_dir>/events/{date}/{session_id}-{pid}.arrow`; a large session rotates into numbered segment files (`{session_id}-{pid}_0001.arrow`, ...)

Each event carries only its own fields — `SessionStarted` carries the session/station/operator metadata once (and never a `run_id`); `RunStarted` carries the run/UUT context; `MeasurementRecorded` carries just the measurement. The flat run rows fill in the shared context when they're written.

## ChannelStore — Time-Series Data

Instrument reads that produce arrays, waveforms, or high-frequency scalar streams go to the ChannelStore. The event carries a compact reference URI (`channel://scope.ch1.waveform?session=…`) that points at the data, instead of the bulk samples. A reference to a reading taken at one UUT pin also names the pin: `channel://v_sense?session=…&uut_pin=TP2`.

- **Write path:** samples are buffered and written to rotating Arrow segments (each closed and readable after every flush).
- **Read path:** query the channel back, with optional downsampling for plotting.
- **Storage:** `<data_dir>/channels/{date}/{channel_id}_{session_short}.arrow`, or `{channel_id}~{wiring}_{session_short}.arrow` when the reading came through an instrument or fixture connection, or in a multi-site run (the `~{wiring}` tag identifies that wiring and site); rotated segments get a numeric suffix (`..._001.arrow`). See the [channels schema](../../reference/data/channels-schema.md#file-layout).

A stream (a channel name plus its wiring, and its site in a multi-site launch) gets its own IPC file with a schema inferred from the first write. Segment rotation ensures files are always readable (closed after each flush).

## RunStore — Analysis-Ready Results

The run store produces analysis-ready parquet files with `run`, `step` and `vector` rows (the `record_type` column), every row carrying its full context and the measurements nested inside it. This is what you query with DuckDB, Polars, or Spark for yield analysis and SPC.

- **Write path:** the runs daemon collects events as a run executes and writes the per-run parquet when the run ends.
- **Read path:** any Parquet reader (DuckDB, Polars, pandas).
- **Storage:** `<data_dir>/runs/runs/{date}/{timestamp}_{run_id8}_{serial}.parquet` for pytest runs; runs from the catch-all results client land in `<data_dir>/runs/{date}/`

The parquet files are built from the event stream — if the schema changes, they can be rebuilt from events.

### Live streaming + crash safety

During execution, the runs daemon (a separate process) holds row state and writes a single per-run parquet at run end. The operator UI subscribes through the event store's subscription for live updates — there is no separate JSONL journal on disk. If the producing process is killed before the run ends, the daemon's orphan sweep detects the dead producer and closes the run with `run_outcome = aborted`.

## FileStore — Captured Artifacts

Bulk artifacts — scope screenshots, camera frames, vendor capture files (`.tdms`, NPZ), any blob — go to the FileStore. Like the ChannelStore, the event carries a compact `file://` reference instead of the bytes.

- **Write path:** `observe(name, value)` with an image / `bytes` / `Path`, or `files.write` / `files.stream` directly.
- **Read path:** fetch the artifact by its `file://` reference.
- **Storage:** `<data_dir>/files/{date}/{session_id}/{filename}`

See [the three verbs](three-verbs.md) for how a test routes a value to the FileStore.

## How They Relate

```text
Events (source of truth)
  ├── RunStore — per-run parquet, written when the run ends
  ├── ChannelStore — time-series; events carry a channel:// reference
  └── FileStore — artifacts; events carry a file:// reference
```

1. All activity flows through the EventStore — the source of truth.
2. The runs daemon collects events and writes a per-run parquet when the run ends.
3. Array/waveform values write to the ChannelStore and artifacts to the FileStore; the event keeps a `channel://` or `file://` reference.
4. Queries join across stores using `session_id`.

## Storage Layout

```text
<data_dir>/
├── events/                    # EventStore
│   ├── 2026-03-10/
│   │   └── {session_id}-{pid}.arrow
│   ├── _index.<fingerprint>.duckdb   # event query index (disposable)
│   └── _epochs.json
├── channels/                  # ChannelStore
│   ├── 2026-03-10/
│   │   ├── dmm.voltage_{session_short}.arrow
│   │   └── scope.ch1.waveform_{session_short}.arrow
│   ├── _index.<fingerprint>.duckdb   # channel descriptors + query index (disposable)
│   └── _epochs.json
├── files/                     # FileStore
│   ├── 2026-03-10/
│   │   └── {session_id}/
│   │       └── setup_photo.png
│   ├── _index.<fingerprint>.duckdb   # file catalog + query index (disposable)
│   └── _epochs.json
└── runs/                      # RunStore (parquet)
    ├── runs/
    │   └── 2026-03-10/            # pytest runs
    │       └── 20260310T143022Z_a1b2c3d4_SN001.parquet
    ├── _index.<fingerprint>.duckdb   # content-addressed query index (see below)
    └── _epochs.json
```

Sessions are not a stored entity — they're derived from events at query time.

## Where the data dir lives

`<data_dir>` defaults to a shared per-user directory so every project on the machine sees the same results pool — `testerkit runs`, `testerkit serve`, and DuckDB queries see everything.

Resolution order (first match wins):

1. Explicit `--data-dir` argument or `data_dir=` parameter
2. `data_dir` field in the project's `testerkit.yaml`
3. `$TESTERKIT_HOME/data`, when the `TESTERKIT_HOME` environment variable is set
4. `~/.local/share/testerkit/data/` (platform default via `platformdirs`)

To isolate a project's results from the shared pool, add to `testerkit.yaml`:

```yaml
# testerkit.yaml
name: my-project
data_dir: data       # writes to ./data/ instead of the global pool
```

## Schema versioning

Every parquet file, event log segment, channel file and file sidecar carries a schema version stamp. The key differs per store: runs parquet and channel files use the footer/schema metadata key `schema_version`; event segments carry both `schema_version` (envelope) and `event_catalog_version` (event payload catalog) in the Arrow schema metadata; file sidecars (`{filename}.meta.json`) carry a `schema_version` JSON field. The runs, event envelope, event catalog, channel and file stores are all at `0.2`; in runs parquet the stamp is stored in the file's footer metadata under the key `schema_version`; it is not a column (see [parquet schema](../../reference/data/parquet-schema.md)). Read it from a runs parquet:

```sql
SELECT decode(value) AS schema_version
FROM parquet_kv_metadata('data/runs/runs/2026-03-10/20260310T143022Z_a1b2c3d4_SN001.parquet')
WHERE decode(key) = 'schema_version'   -- 0.2
```

Before 1.0 the **minor number is the epoch**. Within an epoch and across an epoch change the rules differ:

- **Within an epoch (`0.2`):** a release may add a new optional column. Older files simply lack it, and `read_parquet(..., union_by_name=true)` reads it as NULL for those rows. Existing columns keep their names, types and meaning. The version stamp does not change.
- **Epoch change (`0.1` to `0.2`):** a breaking reshape. Columns may be renamed, removed or change meaning. `0.2` renamed run, step, measurement, instrument, channel and file columns (for example `part_id` to `part_definition`); the full list is in the `0.2` data-epoch entry of the CHANGELOG.
- **No adapters ship for old epochs.** TesterKit's readers accept only the current version. Files stamped `0.1`, or with no stamp, are skipped: they do not appear in the CLI, web UI, `testerkit data promote` or the Grafana server, and the readers of all four stores (events, runs, channels, files) log `Skipping unsupported (unstamped/unknown) schema in <path>` once per file per process. A file stamped with a newer version than the running TesterKit knows is not read yet. Events, channels and files log that at debug level only and read the file once a TesterKit that knows its version runs. A run file is listed as `newer format` in Results and by `testerkit runs --refused`, and `testerkit runs add-again` tries it again after an upgrade. Nothing is migrated or deleted; the files stay on disk.
- **Keep epochs apart.** Do not point a direct DuckDB query at a directory that holds files from two epochs. A column renamed between epochs reads as NULL for the files that have the old name, with no error. Regenerate the data at the current epoch, or move old-epoch files out of the data dir.

The `record_type` values written at rest (`'run'`, `'step'`, `'vector'`) and the identity keys are fixed for the `0.2` epoch:

| Grain | Key |
|-------|-----|
| step | `(run_id, step_path, step_retry, vector_outer_index)` |
| vector | step key + `vector_index, vector_retry` |
| measurement | vector key + `ordinal` (the position in the nested `measurements` list; `measurements[].name` can repeat). A step row can also carry measurements; there the key is the step key + `ordinal`. |

```sql
-- Query files from one epoch (0.2); union_by_name null-fills columns added later within it
SELECT station_definition, project_name, run_outcome
FROM read_parquet('~/.local/share/testerkit/data/runs/**/*.parquet',
                  union_by_name=true)
```

1.0 has not been cut. After it, the major number becomes the epoch and a minor release is additive only.

## The DuckDB query index

Every store keeps a DuckDB index alongside its data files, to speed up queries like `testerkit runs` and the web UI. The index is always a **disposable cache** — it rebuilds from the parquet, Arrow or file-catalog data underneath. Deleting an index file never loses data.

Every store's index is **content-addressed**. The file name embeds a short fingerprint of the query it serves — the shape of the projection (its table and view definitions, plus the registered schema adapters and accepted schema versions; for the runs index, also the SQL that computes the values it stores) — as `_index.<fingerprint>.duckdb`. The TesterKit version is not part of the fingerprint; it is recorded as provenance, and an `_epochs.json` beside the index records, per fingerprint, every version that has used it ("seen by") and when it was last used. A projection change never rewrites an existing file in place: it produces a different fingerprint, and the next build writes a *new* file alongside any older ones. A new index file appears only when the projection changes, so two TesterKit versions with the same projection share one file, while a version pinned to an older projection keeps opening its own, untouched by a newer index built next to it.

### How new files reach the index

A store's writer tells its daemon about each new file as it is written (a finished run, a closed channel segment, a new artifact), so the index sees it at once. If the daemon was not running at that moment, the daemon catches up when it starts: each index records the newest date folder it has reconciled, and a start reads that folder, the day before it, and every newer folder. That covers a run that crossed midnight and landed in the previous day's folder. Start-up cost follows the time the daemon was down, not the size of your history.

A file placed by hand into an older date folder is **not** found by that catch-up. For runs, `testerkit data index build` finds it: it has the runs daemon read every date folder and waits until that is done. For the other stores, force a full rebuild: `testerkit data index build --rebuild --store <store>` (`events`, `channels`, `files` or `all`), or `testerkit data reindex --store <store>`. A freshly built or rebuilt index always reads every folder once.

### Managing index files

`testerkit data index` manages the index files of all four stores (called *epochs* — one per fingerprint). Output labels each epoch `runs`, `events`, `channels` or `files`. Every subcommand except `rm` takes `--store runs|events|channels|files|all` (repeatable) to act on only the stores you name; left out, it acts on all four.

```cli
$ testerkit data index list
  STORE   FINGERPRINT   SCHEMA  BUILT BY  SEEN BY       ROWS     SIZE     LAST SEEN
* runs    a1b2c3d4e5f6  0.2     0.6.0     0.6.0         1,204    18.2 MB  just now
* events  9a8b7c6d5e4f  0.2     0.6.0     0.6.0         412,090  96.0 MB  just now
  runs    f0e1d2c3b4a5  0.2     0.5.0     0.5.0, 0.6.0  1,204    17.9 MB  6 days ago

$ testerkit data index build            # warm the current epoch of all four stores
$ testerkit data index build --store runs --store events   # only these two
$ testerkit data index build --rebuild --store all   # discard the current epochs, rebuild fresh
$ testerkit data index rm f0e1d2c3b4a5  # drop one epoch by its fingerprint prefix
$ testerkit data index prune            # reap epochs no recent version has touched
```

- `list` — every epoch present, with its fingerprint, schema version, the TesterKit version that built it, every version that has since read it, row count, size, and last access.
- `build` — warms the runs epoch matching the currently installed TesterKit version by ingesting from parquet, and starts the events, channels and files daemons so their epochs build in the background. `--store` limits it to the stores you name. `--rebuild` discards current epochs first for a clean rebuild and requires `--store` to say which; without it the command lists the choices with the number of files each would rebuild from.
- `rm <fingerprint-prefix>` — deletes one epoch (any of the four stores). Refuses to remove the epoch actively serving queries unless `--force`.
- `prune` — removes epochs no recent TesterKit version has touched. For each store separately, it keeps the current epoch, the `--keep-last 3` most-recently-seen epochs (the current epoch counts toward the three), and every epoch seen within `--older-than 30d`. Epochs with no recorded last-seen time are never removed. `--dry-run` previews.

None of these touch the parquet or event files. Nothing is ever removed automatically; only these commands remove an epoch. Every command is safe to run at any time — the worst case is that the next query pays the cost of a rebuild.

To force a rebuild of every index, run `testerkit data reindex`: it stops the runs, events, channels and files index daemons and deletes their `_index*.duckdb` files, and they rebuild on the next access. `--store` limits it to the stores you name. A projection change also rebuilds an index by itself under a new fingerprint.

## Mixed versions on one machine

When multiple projects use different TesterKit versions but share the global results directory:

| Layer | What happens | User impact |
|---|---|---|
| Parquet files | Each version writes the schema of its epoch. Within an epoch, newer files may have more columns. | NULL values for columns added after the file was written. Files from an older epoch are refused, not read. |
| Runs query index | Content-addressed: each projection has its own epoch file, keyed by its fingerprint; versions with the same projection share one. Old and new epochs coexist in `<data_dir>/runs/` without contention. | `testerkit data index list` shows every epoch present; nothing to migrate by hand. Run `testerkit data index prune` to reclaim disk from epochs no version uses anymore. |
| Channels / files query index | Content-addressed like the runs index: each projection uses its own `_index.<fingerprint>.duckdb`; versions with the same projection share it. | Old index files stay on disk until you remove them with `testerkit data index prune` or `testerkit data index rm`. |
| Web UI / CLI | Shows whatever the current process's index has. | Some fields may be empty for older runs. |

The rule: within one epoch, newer is a superset. An older TesterKit version reading newer results in the same epoch ignores unknown columns; a newer version reading older results in the same epoch sees NULL for missing columns. Across epochs nothing is read: a version refuses files stamped with another epoch (see [Schema versioning](#schema-versioning)). No version corrupts or downgrades another's data.

## See also

**Same topic, other quadrants:**

- [Reference → Parquet schema](../../reference/data/parquet-schema.md) — column-level reference for the materialized run rows
- [Reference → Query API](../../reference/data/query-api.md) — `RunsQuery` / `StepsQuery` / `MeasurementsQuery` — the read path over the run store
- [Reference → `testerkit data index`](../../reference/cli.md#testerkit-data-index-group) — full flag reference for `list` / `build` / `rm` / `prune`
- [How-to → Querying events](../../how-to/data/querying-events.md), [Querying channels](../../how-to/data/querying-channels.md) — task recipes against each store
- [How-to → Export results](../../how-to/data/export-results.md) — pulling rows out of the parquet store
- [Integration → Lakehouse import](../../integration/data/lakehouse-import.md) — pulling TesterKit parquet into your warehouse

**Sibling concepts:**

- [Event log](event-log.md) — the source-of-truth event stream
- [Event sourcing](event-sourcing.md) — why the platform is event-sourced
- [Sessions](sessions.md) — the observation window that keys events
- [Flight streaming](flight-streaming.md) — the cross-process query model
