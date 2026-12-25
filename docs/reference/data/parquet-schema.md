# Parquet Storage Schema

Each TesterKit run produces **one Parquet file**. The file has two layers: the at-rest format and the query projection.

**At-rest — three row types.** Every row carries an explicit `record_type` discriminator with one of three values:

- `record_type = 'run'` — exactly one row per file. Carries run-level identity, timing, outcome, plus UUT / station / project / git / environment context, and the run's own `inputs` / `outputs` (see [Run-level inputs and outputs](#run-level-inputs-and-outputs)).
- `record_type = 'step'` — one row per step execution (per `step_path`, per retry). Carries the step's identity, timing, and rolled-up outcome — and, when the step measures directly, its own `inputs` / `outputs` / `measurements`. `vector_index` is always NULL on a step row; if the step is nested inside a parent loop, the iteration it ran under is carried by `vector_outer_index`.
- `record_type = 'vector'` — a **condition point**: one row per iteration of a sweep or in-body loop (the `vectors` fixture / `run_vector`). Present **only** when a step loops — a step that measures directly emits no vector rows. Each vector row carries that point's own `inputs` / `outputs` / `measurements`, with `vector_index` its 0-based position in the loop.

**Measurements are nested, not rows.** Measurements live in a `measurements` column — a typed nested list (`LIST<STRUCT>`) — on whichever row owns them: the **step row** for a directly-measured step, or the **vector row** for a swept one. Each struct holds `name`, `value`, `unit`, `outcome`, `timestamp`, `limit_*`, `characteristic`, `spec_ref`, and signal-path fields (`uut_pin`, `fixture_connection`, `instrument_role`, `instrument_channel`). There is no at-rest `record_type = 'measurement'` row.

**Query projection.** The [Query API](query-api.md) UNNESTs the nested measurements from **both step and vector rows** into the `measurements` view, one row per measurement. That view has no `record_type` column: it is its own view, and you query it by name (`SELECT ... FROM measurements`). The `record_type` discriminator exists only in the at-rest file. The `inputs` / `outputs` lanes (from either row type) are also projected into two separate EAV tables, `inputs` and `outputs` (the table name IS the role — no `role` column), for query-time access. Query output shape is byte-stable regardless of at-rest format changes.

**Run identity lives once.** The query projection's derived tables each carry only their own grain's columns plus a `run_id` foreign key — run identity (UUT / station / part / project / git / environment context) lives once, in the `runs` table, the `measurements` view joins the full run identity back in, the `instruments` view joins a subset (session, run start/end/outcome, UUT serial and part number, part and station definition, station hostname, project, operator name), and the `steps` and `vectors` views join only a few run fields. Reads always see the same full column set as before; only the storage underneath is normalized.

This page mirrors the canonical at-rest schema; the column names and types here match what `read_parquet` returns.

## File layout

```text
<data_dir>/runs/runs/{date}/                # runs written from events (pytest runs)
├── {timestamp}_{run_id8}_{serial}.parquet  # Run + step + vector rows; measurements nested in the step or vector row that owns them
└── {timestamp}_{run_id8}.parquet           # Same shape, no UUT serial (dev runs)

<data_dir>/runs/{date}/                     # runs from the catch-all results client
└── {timestamp}_{run_id8}_{serial}.parquet  # Same shape

<data_dir>/files/{date}/{session_id}/
├── scope_waveform.npz                      # Large values written through the FileStore
├── camera_image.png
└── ...
```

Large values (waveforms, images, files) are not stored beside the run file. They go to the FileStore ([files schema](files-schema.md)) under `<data_dir>/files/`, and the `outputs` entry holds a `file://{date}/{session_id}/{filename}` URI. Files written by `observe()` keep the observation's name (`debug_log.txt`, `iv_curve.npz`); only the reference-saver path prefixes the name with `{vector_id8}_`, the first 8 characters of the vector id. A `Waveform` or numeric array recorded with `observe()` goes to the ChannelStore ([channels schema](channels-schema.md)) instead when it is wired (a numeric array raises `RuntimeError` without one), and the entry holds a `channel://` URI. Older runs keep `file://_ref/{filename}` URIs that resolve to a `{stem}_ref/` directory next to the parquet file.

Timestamps are UTC and sort naturally. The 8-char `run_id` sits right after the timestamp (the trailing serial is optional, so its absence never shifts the leading parts) and disambiguates two runs of the same serial that start in the same second. DuckDB / Spark / Polars / Pandas all read the file directly with `read_parquet`.

## Discriminator

| Column | Type | Description |
|--------|------|-------------|
| `record_type` | string | `'run'`, `'step'`, or `'vector'`. At-rest column; the Query API `measurements` view does not carry it. |

**At-rest row types (three):**
- `run` — one row per run; run-level metadata (start/end timestamps, UUT serial, station, outcome).
- `step` — one row per step execution, keyed `(step_path, step_retry, vector_outer_index)`; `step_type` and `step_target`, timing, rolled-up outcome, and the step's own `inputs` / `outputs` / `measurements` when it measures directly.
- `vector` — a condition point: one row per sweep / in-body-loop iteration, keyed `(step_path, vector_outer_index, vector_index, vector_retry)` (it also carries the enclosing `step_retry`). `vector_outer_index` is NULL for a top-level loop and set only when the loop is nested inside a parent loop. Present only when a step loops. Carries that point's `inputs` / `outputs` lane columns and a nested `measurements` list.

**Measurements are not a row type.** The Query API UNNESTs the nested `measurements` list from **both step and vector rows** into the `measurements` view. Against the parquet file, UNNEST the list yourself (see [Querying examples](#querying-examples)).

To list steps: `WHERE record_type = 'step'`. To list vectors: `WHERE record_type = 'vector'`. To list measurements: `SELECT ... FROM measurements` through the Query API, or UNNEST `measurements` off the file. All kinds: omit the filter.

## Identity & timing

| Column | Type | Description |
|--------|------|-------------|
| `session_id` | string | Session UUID — groups runs that ran together in one `testerkit serve` / `pytest` invocation |
| `run_id` | string | Run UUID — primary key for the run |
| `site_index` | int64 | Multi-UUT site index, 0-based; always present, default `0` (a single-UUT run stores `0`, never NULL) |
| `site_name` | string | Optional human label for the site (NULL when unnamed or single-UUT) |
| `run_started_at` | timestamp[us, UTC] | When the run started |
| `run_ended_at` | timestamp[us, UTC] | When the run ended |
| `step_name` | string | Test function or class name |
| `step_index` | int64 | 0-based position of the step within its parent sequence; resets for each parent, and the variants of a sweep share one value. It is not a run-wide order |
| `step_path` | string | Hierarchical path, e.g. `TestPower/test_efficiency` |
| `step_started_at` | timestamp[us, UTC] | Step start (NULL for unrun planned steps) |
| `step_ended_at` | timestamp[us, UTC] | Step end |
| `step_target` | string | What the step runs. For a `test` step, the pytest node id (`tests/test_power.py::TestPower::test_efficiency`); for a `sequence` group row, the test class's node id, the id of the sequence a call step calls, or, for a sequence whose own `sweeps` loop its steps, that sequence file's node id. A step in a YAML sequence carries its `test:` value; a `prompt` step carries the prompt message. A swept step's row and its vector rows carry the target without the `[variant]` id (`...::test_efficiency`, not `...::test_efficiency[3.3]`). |
| `step_type` | string | `test` for a test function; `action` for an `action:` step; `prompt` for a prompt step; `sequence` for a group row (a test class or a call) |
| `step_markers` | string | Names of the markers on the test, sorted and comma-joined; includes class- and module-level markers; `NULL` when there are none and always `NULL` on `sequence` group rows |
| `step_retry` | int64 | 0-based step retry counter (0 = first execution); a step retry makes a new step row |
| `vector_index` | int64 | Position in the loop; **NULL on run and step rows**, 0..N on vector rows. For a class-level sweep combined with a method-level sweep it counts across the whole expansion; in a `vectors` fixture loop it restarts for each outer iteration |
| `vector_outer_index` | int64 | The enclosing parent-loop iteration a nested step/vector ran under; NULL when not nested |
| `vector_retry` | int64 | 0-based retry counter (0 = first execution); NULL on run and step rows |
| `vector_started_at` | timestamp[us, UTC] | Vector start |
| `vector_ended_at` | timestamp[us, UTC] | Vector end |

## Who — operator

| Column | Type | Description |
|--------|------|-------------|
| `operator_id` | string | From the `--operator` option; NULL when not passed |
| `operator_name` | string | Human-readable name. Always NULL on pytest runs |

## What — UUT

| Column | Type | Description |
|--------|------|-------------|
| `uut_serial_number` | string | From `--uut-serial` |
| `uut_part_number` | string | Operator-facing part identifier (NOT `part_definition`) |
| `uut_revision` | string | Hardware revision |
| `uut_lot_number` | string | Manufacturing lot |
| `uut_identity_source` | string | How the part number was captured: `entered` (given on the command line) or `config` (copied from the only part file); NULL otherwise |

## What — part spec

| Column | Type | Description |
|--------|------|-------------|
| `part_definition` | string | Id of the part definition (the part YAML's file name) |
| `part_name` | string | Human-readable part name |
| `part_revision` | string | Spec revision |

## Where — station

| Column | Type | Description |
|--------|------|-------------|
| `station_definition` | string | Id of the station definition (the station YAML's file name) |
| `station_name` | string | Human-readable station name |
| `station_location` | string | Physical location |
| `station_hostname` | string | The machine's hostname; the operator-facing identifier for the physical bench |
| `station_serial_number` | string | Station serial number. Not filled yet; always NULL |
| `station_manufacturer` | string | Station manufacturer. Not filled yet; always NULL |
| `station_model` | string | Station model. Not filled yet; always NULL |
| `station_utc_offset_minutes` | int32 | The station's local-time offset from UTC when the run started, in minutes, east positive (Los Angeles in summer is `-420`, Nepal `+345`); between `-720` and `+840`. TesterKit computes it from the station YAML [`timezone:`](../configuration.md#station--stationsidyaml) zone when the station sets one, and otherwise from the machine's clock at the run's start. A CI runner or container whose clock is on UTC records `0` unless the station sets `timezone:`. Run, step, and vector rows all carry the same value. It decides the run's [station day](../operator-ui/measurements.md#station-days): the date of `run_started_at` shifted by this many minutes, or the UTC date of `run_started_at` when the offset is NULL. Compute the shift on the UTC instant, for example `CAST(timezone('UTC', run_started_at) + INTERVAL (COALESCE(station_utc_offset_minutes, 0)) MINUTE AS DATE)` in DuckDB. A plain `CAST(run_started_at AS DATE)` follows the DuckDB session time zone and can return a different day. Empty (NULL) on runs recorded before this column was added. |
| `station_timezone` | string | IANA name of the station's time zone (for example `America/Los_Angeles`), used only to label days. TesterKit takes it from the station's [`timezone:`](../configuration.md#station--stationsidyaml) setting when the station has one (an unknown zone name fails station validation), and otherwise from the machine's own setting. With `timezone:` set, the name is always stored and `station_utc_offset_minutes` comes from that same zone. Without it, the value is NULL when the machine's zone name can't be determined or its offset at the run's start disagrees with `station_utc_offset_minutes`. Run, step, and vector rows all carry the same value. Empty (NULL) on runs recorded before this column was added. A `timezone:` change applies only to runs that start afterward. |

Files recorded before these two columns existed lack them. A bare `read_parquet('data/runs/**/*.parquet')` over old and new files needs `union_by_name=true` to fill the missing columns with NULL; the [Query API](query-api.md) fills them automatically. The same applies to `machine_id` below.

## Where — machine

| Column | Type | Description |
|--------|------|-------------|
| `machine_id` | string | Random UUID4 identifying the physical controller (one per machine, shared across every project on it). Generated once and persisted outside any project's data dir; distinct from `station_definition` (the config-assigned test-station identity) and from the OS `machine-id`. Nullable — additive column, absent on runs written before it existed. Captured at the session level (a session can exist with no run) and inherited here. |

## What config — run configuration

| Column | Type | Description |
|--------|------|-------------|
| `config_hash` | string | SHA-256 of the run's config manifest: the config sections the run used (project settings, profile, station, part, fixture, instrument definitions, sequence), the overrides given at launch, and the phase decision with its reasons. Two runs with the same config have the same hash. The manifest itself is a run file, `run_config.json`, written beside the run. Nullable — additive column, absent on runs written before it existed. |

## Where — fixture

| Column | Type | Description |
|--------|------|-------------|
| `fixture_definition` | string | Id of the fixture definition (the fixture YAML's file name) |
| `fixture_serial_number` | string | Fixture serial number. Not filled yet; always NULL |
| `fixture_manufacturer` | string | Fixture manufacturer. Not filled yet; always NULL |
| `fixture_model` | string | Fixture model. Not filled yet; always NULL |

## Where — instruments (`instruments` lane — at-rest format)

Instrument identity and calibration traceability for the run, captured from the pytest fixtures the test used. Stored at rest in the `instruments` column as a typed nested list — `LIST<STRUCT>` — one struct per instrument. Every row carries the column; the run row holds the full inventory.

**Entry structure** (one item in the `instruments` list):

| Field | Type | Description |
|---|---|---|
| `role` | string | Role name (e.g. `dmm`, `psu`) |
| `definition` | string | Id of the role's instrument definition; NULL when the role has none |
| `driver` | string | Driver class path |
| `resource_name` | string | VISA address |
| `protocol` | string | Protocol (`"visa"`, `"daqmx"`, …) |
| `manufacturer` | string | From `*IDN?` or YAML config |
| `model` | string | Model number |
| `serial_number` | string | Serial number the instrument reported; when it reported none, the role's `serial_number` from the station file (`identity_source` says which) |
| `firmware` | string | Firmware version |
| `cal_due` | string | Calibration due date (ISO 8601) |
| `cal_last` | string | Last cal date (ISO 8601) |
| `cal_certificate` | string | Cal certificate number |
| `cal_lab` | string | Cal lab name |
| `mocked` | bool | True if the instrument ran in mock mode; takes the latest event's value |
| `identity_source` | string | Where the identity came from: `reported` (the driver), `config` (the role's `serial_number` in the station file) or `none` |
| `cal_source` | string | Where the calibration date came from: `reported` (the driver), `config` (an asset record) or `none` |
| `connected` | bool | `false` after the run-start event, `true` once the instrument has connected; takes the latest event's value |

Each role has exactly one entry; for every text field the latest non-empty value wins.

For real hardware, identity comes from `*IDN?` at session start. For mock instruments, identity comes from the instrument YAML configs.

The Query API materializes these structs into the `instruments` table (one row per instrument per run) at ingest, so per-instrument queries select named columns instead of unnesting the nested list:

```sql
-- DuckDB: one row per instrument per run, via the materialized table
SELECT role, serial_number, cal_due, count(DISTINCT run_id) AS runs
FROM instruments
GROUP BY role, serial_number, cal_due;
```

To read the nested list directly off the parquet (e.g. an external lakehouse ingest):

```sql
-- DuckDB: unnest the instruments struct off the run row
SELECT
    i.role AS instrument,
    i.serial_number AS serial,
    i.cal_due AS cal_due
FROM read_parquet('data/runs/**/*.parquet'), UNNEST(instruments) AS t(i)
WHERE record_type = 'run';
```

## Test context

| Column | Type | Description |
|--------|------|-------------|
| `test_phase` | string | `development`, or a phase named under `phases:` in `testerkit.yaml` (the results client keeps any name it is sent). A rehearsal (`--rehearse`) is `development` |
| `sequence_id` | string | Id (file name without extension) of the selected sequence; NULL on a run with no sequence |
| `profile_id` | string | Name of the active profile (`--test-profile`); NULL when no profile is active |
| `project_name` | string | Project name from `testerkit.yaml` |
| `git_commit` | string | Code version at test time |
| `git_branch` | string | Branch at test time |
| `git_remote` | string | Remote URL at test time |

## Input conditions (`inputs` lane — at-rest format)

At rest, a step's commanded conditions — or, for a swept iteration, a vector's — are stored in that row's `inputs` column as a typed nested list: `LIST<STRUCT<name, value_type, value_int, value_double, value_bool, value_text, value_timestamp, value_json, unit, uut_pin, source_method>>`. One struct per parameter; `value_type` selects which `value_*` field holds the actual value.

The Query API projects these lane structs into the `inputs` EAV table (keyed by `name` — the table IS the role) for query-time access. See [Query API](query-api.md) for how to select input fields in analysis.

**Entry structure** (one item in the `inputs` list):

| Field | Type | Description |
|---|---|---|
| `name` | string | Parameter name (e.g. `vin`, `temperature`) |
| `value_type` | string | Value type tag: `scalar:int`, `scalar:float`, `scalar:bool`, `scalar:str`, `scalar:datetime`, `uri`, `list`, `dict`, or `other:<type>` for any other Python type (e.g. `other:Waveform`) |
| `value_int` | int64 | Set when `value_type = 'scalar:int'`; NULL otherwise |
| `value_double` | float64 | Set when `value_type = 'scalar:float'`; NULL otherwise |
| `value_bool` | bool | Set when `value_type = 'scalar:bool'`; NULL otherwise |
| `value_text` | string | Set when `value_type` is `scalar:str`, `uri`, or `other:<type>` (the value's `repr`); NULL otherwise |
| `value_timestamp` | timestamp[us, UTC] | Set when `value_type = 'scalar:datetime'`; NULL otherwise |
| `value_json` | string | Set when `value_type` is `list` or `dict`; NULL otherwise |
| `unit` | string | Engineering unit set via `context.configure(key, value, unit="V")` |
| `uut_pin` | string | UUT pin driven by this input (NULL if not applicable) |
| `source_method` | string | How the value was captured: `code` (the default), `operator` (a prompt answer, or any `required_inputs` value), `agent` (a prompt an AI agent answered itself), or `stand_in` (a prompt answered by the auto-confirm switch). Every entry carries one. |

**`NaN` and infinity in `value_json`.** `value_json` is strict JSON, which has no number for them, so a list or dict holds each one as `{"$numberDouble": "NaN"}`, `{"$numberDouble": "Infinity"}` or `{"$numberDouble": "-Infinity"}` (MongoDB's extended form). A dict of your own whose only key is `$numberDouble` is written with one more `$`. Undo both when you read the file with your own tools:

```python
import json
import re


def unwrap(found):
    if len(found) == 1:
        [(key, inner)] = found.items()
        if key == "$numberDouble":
            return float(inner)
        if re.fullmatch(r"\$\$+numberDouble", key):
            return {key[1:]: inner}
    return found


value = json.loads(value_json, object_hook=unwrap)
```

`value_double` holds the number itself. The `.json` files in the files store use the same form, and the TesterKit Python API, pages, reports and CLI undo it for you.

**Naming convention** (applies to `name` inside each entry):

| Type | Pattern | Examples |
|------|---------|----------|
| Spec conditions | bare name | `temperature`, `load`, `vin` |
| Implementation details | fixture-prefixed | `psu.voltage`, `dmm.sample_count` |

Bare names are spec-relevant for condition matching; prefixed names are stimulus/settings. Convention is enforced by docs, not by the writer.

## Observations (`outputs` lane — at-rest format)

Observations are measured context — readings captured during the test, not commanded values. Stored at rest in the `outputs` column with the same `LIST<STRUCT>` shape as `inputs`. The Query API projects these into the `outputs` EAV table.

Each struct entry encodes one observation under `name`. Non-scalar payloads are stored outside the row and referenced by URI in the `value_text` field with `value_type = 'uri'`. `observe()` sends a `Waveform` to the ChannelStore (`channel://` URI) when one is wired, and to the FileStore (`file://` URI) otherwise. A numeric array needs the ChannelStore: `observe()` raises `RuntimeError` for one when none is wired. Other payloads always go to the FileStore:

| Data Type | Storage format | `value_text` example |
|-----------|----------------|----------------------|
| Scalar (float / int / str / bool) | inline in appropriate `value_*` field | n/a — uses typed field |
| `Waveform` | ChannelStore; FileStore `.npz` with t0, dt, Y, attributes when no ChannelStore | `channel://...` or `file://{date}/{session_id}/scope_waveform.npz` |
| `XYData` | `.npz` with x, y, x_unit, y_unit, x_name, y_name | `file://{date}/{session_id}/iv_curve.npz` |
| `numpy.ndarray` | ChannelStore only; `RuntimeError` when no ChannelStore is wired | `channel://...` |
| `Path` | copied, extension preserved | `file://{date}/{session_id}/debug_log.txt` |
| Pydantic model | `.json` | `file://{date}/{session_id}/protocol_trace.json` |
| `bytes` | `.bin` | `file://{date}/{session_id}/raw_data.bin` |

```python
from testerkit.data.backends.parquet import load_file, is_file_reference

if is_file_reference(column_value):
    data = load_file(parquet_path, column_value)
```

## Measurement fields (projected from nested struct)

At rest, measurements live in the owning row's `measurements` column — the step row for a direct measurement, the vector row for a swept one — as a `LIST<STRUCT>`. The fields below are exposed as flat columns of the Query API `measurements` view.

| Column | Type | Description |
|--------|------|-------------|
| `measurement_name` | string | `"output_voltage"`, `"efficiency"`, ... |
| `measurement_timestamp` | timestamp[us, UTC] | When the measurement was recorded |
| `measurement_value` | float64 | Measured value (scalar; non-scalar payloads go to the FileStore or ChannelStore via the `outputs` lane) |
| `measurement_unit` | string | Units (`V`, `A`, `%`, ...) |
| `measurement_outcome` | string | `passed` / `failed` / `skipped` / `errored` / `aborted` / `terminated` / `done` |

## Limits (`measurements` view columns)

| Column | Type | Description |
|--------|------|-------------|
| `limit_low` | float64 | Lower bound (NULL if no lower limit) |
| `limit_high` | float64 | Upper bound (NULL if no upper limit) |
| `limit_nominal` | float64 | Expected / target value |
| `limit_comparator` | string | `GELE`, `EQ`, `GE`, `LE`, `GELT`, `GTLE`, `GTLT`, `GT`, `LT`, `NE` |

## Spec traceability

| Column | Type | Description |
|--------|------|-------------|
| `characteristic` | string | Characteristic key from the part YAML (e.g. `"output_voltage"`) |
| `spec_ref` | string | Human-readable reference with conditions (e.g. `"Table 4.2 @ temp=25"`) |

```sql
-- Yield by characteristic across all parts (direct file — UNNEST required)
SELECT m.characteristic, v.part_definition,
       AVG(CASE WHEN m.outcome = 'passed' THEN 1.0 ELSE 0.0 END) AS yield
FROM read_parquet('data/runs/**/*.parquet') AS v,
     UNNEST(v.measurements) AS t(m)
WHERE v.record_type IN ('step', 'vector')
GROUP BY m.characteristic, v.part_definition;
```

Through the Query API the same query reads the `measurements` view, where `characteristic` and `measurement_outcome` are top-level columns.

## Measurement signal path

| Column | Type | Description |
|--------|------|-------------|
| `uut_pin` | string | UUT pin that was measured |
| `fixture_connection` | string | Fixture routing connection name |
| `instrument_role` | string | Role name of the instrument that took the measurement. Its resource name is `resource_name` on the run's `instruments` entry for that role |
| `instrument_channel` | string | Channel on the instrument |

## Rollup outcomes

| Column | Type | Description |
|--------|------|-------------|
| `step_outcome` | string | Did this step pass overall; for a swept step, the worst outcome across its variants |
| `vector_outcome` | string | Did this vector pass |
| `run_outcome` | string | Did the entire run pass |

## Environment traceability

| Column | Type | Description |
|--------|------|-------------|
| `python_version` | string | e.g. `"3.13.1"` |
| `testerkit_version` | string | Installed TesterKit version |
| `env_fingerprint` | string | First 16 hex characters of the SHA-256 of the first lockfile found, checked in the order `uv.lock`, `poetry.lock`, `Pipfile.lock`, `requirements.txt`; NULL when none exists |

## Run-level inputs and outputs

The run row carries its own `inputs` and `outputs` lists, with the same entry structure as on step and vector rows (`unit`, `uut_pin` on outputs, and `source_method` included).

```python
def test_example(context):
    context.configure("fixture_serial", "FIX-001", level="run")
    context.observe("ambient_temp", 22.4, unit="C", level="run")
```

A value lands on the run row when it is recorded with `level="run"` (the only non-default `level`), when it is recorded before the first step starts, or when it is a parameter of the selected sequence; the sequence's parameters are the run's own inputs. A parameter the sequence itself loops over is recorded per pass on the vector rows, not on the run row. `context` is the one fixture for every level; see [fixtures](../pytest/fixtures.md).

Parquet files carry no file-level `custom_metadata` key.

## `inputs` / `outputs` EAV tables (query projection)

The Query API projects all `inputs` and `outputs` lane entries into two long EAV tables, named `inputs` and `outputs` — the table name IS the role, so there is no `role` column. This is what the [Query API](query-api.md) reads when you select inputs or outputs by name.

| Column | Type | Description |
|--------|------|-------------|
| `name` | string | Entry name as passed to `configure()` or `observe()` |
| `value_type` | string | Value type tag (e.g. `scalar:float`, `scalar:int`, `scalar:bool`, `scalar:str`, `scalar:datetime`, `uri`, `list`, `dict`) |
| `value_int` | int64 | Populated when `value_type = 'scalar:int'` |
| `value_double` | float64 | Populated when `value_type = 'scalar:float'` |
| `value_bool` | bool | Populated when `value_type = 'scalar:bool'` |
| `value_text` | string | Populated when `value_type` is `scalar:str`, `uri`, or `other:<type>` |
| `value_timestamp` | timestamp[us, UTC] | Populated when `value_type = 'scalar:datetime'` |
| `value_json` | string | Populated when `value_type` is `list` or `dict` |
| `unit` | string | Engineering unit |
| `uut_pin` | string | UUT pin (for input-side stimulus entries) |
| `source_method` | string | `code`, `operator`, `agent`, or `stand_in` |
| `run_id` | string | Links back to the run |
| `file_path` | string | Parquet file the entry came from |
| `step_index` | int32 | 0-based position of the step within its parent sequence (see `step_index` above) |
| `step_path` | string | Hierarchical step id (part of the join key) |
| `step_retry` | int64 | Enclosing-step retry (part of the join key) |
| `vector_index` | int64 | 0-based index within the step's sweep (NULL for a step-scope entry) |
| `vector_outer_index` | int64 | Enclosing parent-loop iteration; NULL when not nested |
| `vector_retry` | int64 | Vector retry (NULL for a step-scope entry) |
| `ordinal` | int64 | 0-based position within the carrier's entry list — discriminates a name that repeats on one carrier |
| `index` | int64 | Run-wide, per-name, retry-stable occurrence ordinal |

Querying these tables directly is rarely needed — use the [Query API](query-api.md) (`FieldRef.input("vin")`, `FieldRef.output("v_rail")`) which joins the right one for you and handles type coherence (fails loud if a name carries mixed `value_type`s in scope; auto-resolves when unambiguous).

### Projection tables are a normalized snowflake

The query projection is a **snowflake**: each derived table (`runs`, `steps`, `vectors`, `measurements`, `inputs`, `outputs`, `instruments`) stores only its own grain's columns plus the foreign key to its parent. Run identity lives once in `runs`; step code/timing lives once in `steps`; the swept condition points live in `vectors`; the flat measurement fact and the `inputs`/`outputs` lanes carry only their payload plus the coordinate key that reaches their step/vector. The **views** JOIN back up the hierarchy: `measurements` rebuilds the wide, denormalized row shape with the full run identity; `instruments` adds a subset of run fields; `steps` and `vectors` add only a few. The storage underneath stays normalized (no denormalized copy that can drift). The projection is a persistent on-disk index, derived from the parquet files and reused on later starts when its recorded provenance (including the runs `schema_version` it was built with) matches; otherwise it is rebuilt.

## Message columns

| Column | Type | Description |
|--------|------|-------------|
| `step_message` | string | Why the step record ended as it did; NULL when none was stated |
| `vector_message` | string | Same, on a vector row |
| `run_message` | string | Same, on the run row |

A record keeps any reason that was explicitly stated, on any outcome: a skip reason (`pytest.skip` text, an unmet `requires:`, `not selected (narrowed by ...)`), the text passed to `fail("why")`, the text of an `AssertionError`, error text as `ExcType: message` (no traceback), and a cancelled prompt's text. A step that fails only because a limit was missed has a NULL message; nothing is made up for it.

The run row's `run_message` is set only when the run ends abnormally: operator Stop, a stop from outside (`stopped with Ctrl-C`, `stopped: the terminal was closed`), a crash outside any step, or an `on_fail` stop. The events carry the same text as `message` on `StepEnded`, `VectorEnded`, and `RunEnded` ([event types](event-types.md)).

## Records for work that did not run

A step or sweep vector that never started still has a record, derived from the run's plan (one plan entry per step). These records have NULL `step_started_at` / `vector_started_at`.

| Record | `outcome` | Message |
|--------|-----------|---------|
| Step skipped at collection (narrowed away) | `skipped` | the skip reason |
| Step that never started | NULL | `not started: <run message>` |
| Vector for each unrun sweep vector of a step | NULL | `not started: <run message>`; its `inputs` hold the vector's sweep values |

Where the run ended with no stated message, the text is `not started: the run ended before it started`. While the run is still open the message is NULL.

## Outcome values

| Value | Meaning |
|-------|---------|
| `passed` | All limits satisfied |
| `failed` | One or more limits exceeded |
| `skipped` | Test was skipped (`pytest.skip`, marker, or session-level skip) |
| `errored` | Test errored before pass/fail could be decided |
| `terminated` | Someone stopped the run (keyboard interrupt, signal, operator Stop) and cleanup was attempted; it does not say cleanup worked |
| `aborted` | Run stopped without cleanup, so the rig may not be in a safe state |
| `done` | Value recorded, no judgment made (a `measure` call with no limit). Also a container outcome |

## Comparator values

| Comparator | Pass condition |
|------------|----------------|
| `GELE` | `low <= value <= high` (default) |
| `GELT` | `low <= value < high` |
| `GTLE` | `low < value <= high` |
| `GTLT` | `low < value < high` |
| `EQ` | `value == nominal` |
| `NE` | `value != nominal` |
| `GE` | `value >= low` |
| `GT` | `value > low` |
| `LE` | `value <= high` |
| `LT` | `value < high` |

## Retries

All retries are stored. Each retry produces a new row at that execution's grain — a fresh `step` row for a directly-measured step, or a fresh `vector` row for a swept iteration — so measurement-less retries are captured too. Measurements stay nested on the retried row.

**Mode-1 (parametrize / `testerkit_sweeps` / single / unswept):** each attempt is a separate `step` row; `step_retry` increments per attempt. A test with no swept or parametrized inputs has no vector rows, and its measurements are nested on the step row. Every parametrize or sweep point opens a vector row, and each attempt at that point opens a new one with `vector_retry` incremented (0, 1, 2, ...), so its measurements are nested on that vector row. In the `measurements` view, the UNNESTed measurement rows carry the `step_retry` of their enclosing step.

```text
source               | step_retry | step_outcome | measurement_name | measurement_value
step row             | 0          | failed       | —                | —                  ← first attempt (measurements nested on the step row)
measurements view    | 0          | —            | output_voltage   | 3.50               ← query-time UNNEST
step row             | 1          | failed       | —                | —                  ← first retry
measurements view    | 1          | —            | output_voltage   | 3.48
step row             | 2          | passed       | —                | —                  ← second retry
measurements view    | 2          | —            | output_voltage   | 3.30
```

**Mode-2 (`vectors` fixture):** each attempt at one in-body iteration is a separate `vector` row with the same `vector_index` and an incremented `vector_retry`.

Filter to the final attempt with a window over the retry axis — for step-grained rows, the max `step_retry` per `(run_id, step_path, vector_outer_index)`; for swept rows, the max `vector_retry` per `(run_id, step_path, vector_outer_index, vector_index)`. `vector_outer_index` is NULL unless the step is nested inside a parent loop.

## File-level metadata

Beyond columns, each Parquet file carries metadata:

| Key | Description |
|-----|-------------|
| `environment_json` | Full environment snapshot (Python version, OS, TesterKit version, top-level deps, lockfile hash) |
| `schema_version` | At-rest schema version (`"0.2"`) |

```python
import pyarrow.parquet as pq
from testerkit.environment import EnvironmentSnapshot

pf = pq.ParquetFile("data/runs/runs/2026-05-16/20260516T143025Z_a1b2c3d4_SN001.parquet")
metadata = pf.schema_arrow.metadata
env = EnvironmentSnapshot.model_validate_json(metadata[b"environment_json"])
print(f"Python {env.python_version}, TesterKit {env.testerkit_version}")
```

## Export column naming

When exporting runs to CSV or HDF5, input and output lane entries use `input_` / `output_` prefixes on the field name:

| At-rest lane | Export column / attribute |
|---|---|
| `inputs` entry named `vin` | `input_vin` |
| `outputs` entry named `v_rail` | `output_v_rail` |

## Querying examples

### Load a run with pandas

Measurements are nested in step (and vector) rows at rest. Use DuckDB to UNNEST them first, then load into pandas:

```python
import duckdb
import pandas as pd

# Measurements are nested on step rows (direct) and vector rows (swept).
# UNNEST from both, joined with each row's run/step context.
con = duckdb.connect()
df = con.execute("""
    SELECT
        v.run_id, v.uut_serial_number, v.station_hostname,
        v.step_name, v.step_path, v.vector_index,
        v.step_retry, v.vector_retry,
        v.step_outcome, v.vector_outcome, v.run_outcome,
        m.name  AS measurement_name,
        m.value AS measurement_value,
        m.unit  AS measurement_unit,
        m.outcome AS measurement_outcome,
        m.limit_low, m.limit_high, m.limit_nominal,
        m.uut_pin, m.instrument_role
    FROM read_parquet('data/runs/runs/2026-05-16/20260516T143025Z_a1b2c3d4_SN001.parquet') AS v,
         UNNEST(v.measurements) AS t(m)
    WHERE v.record_type IN ('step', 'vector')
""").df()

# Failures
failures = df[df["measurement_outcome"] == "failed"]
print(failures[["step_name", "measurement_name", "measurement_value",
                "limit_low", "limit_high", "uut_pin", "instrument_role"]])
```

When using TesterKit's [Query API](query-api.md), the UNNEST is already done — select from the `measurements` view.

### Yield by station with DuckDB (direct file — UNNEST required)

Measurements are nested in step (and vector) rows. UNNEST them to get the flat measurement fact:

```sql
SELECT
    v.part_definition,
    v.station_hostname,
    m.name AS measurement_name,
    COUNT(*) AS total,
    SUM(CASE WHEN m.outcome = 'passed' THEN 1 ELSE 0 END) AS passed,
    ROUND(100.0 * SUM(CASE WHEN m.outcome = 'passed' THEN 1 ELSE 0 END) / COUNT(*), 2) AS yield_pct
FROM read_parquet('data/runs/**/*.parquet') AS v,
     UNNEST(v.measurements) AS t(m)
WHERE v.record_type IN ('step', 'vector')
GROUP BY 1, 2, 3
ORDER BY yield_pct ASC;
```

When querying via the TesterKit Query API, the UNNEST is already done — group the `measurements` view by `part_definition`, `station_hostname`, and `measurement_name`.

### Cross-run instrument-failure correlation (direct file)

```sql
WITH inst AS (
    SELECT run_id, i.role, i.resource_name
    FROM read_parquet('data/runs/**/*.parquet'), UNNEST(instruments) AS t(i)
    WHERE record_type = 'run'
)
SELECT
    m.instrument_role,
    inst.resource_name,
    COUNT(*) AS failures
FROM read_parquet('data/runs/**/*.parquet') AS v,
     UNNEST(v.measurements) AS t(m)
JOIN inst ON inst.run_id = v.run_id AND inst.role = m.instrument_role
WHERE v.record_type IN ('step', 'vector')
  AND m.outcome = 'failed'
GROUP BY 1, 2
ORDER BY failures DESC;
```

### Slowest steps across runs

```sql
SELECT
    step_name,
    AVG(EPOCH(step_ended_at) - EPOCH(step_started_at)) AS avg_seconds,
    COUNT(*) AS runs
FROM read_parquet('data/runs/**/*.parquet')
WHERE record_type = 'step'
  AND step_started_at IS NOT NULL
GROUP BY step_name
ORDER BY avg_seconds DESC;
```

## ATML / IEEE 1671 alignment

| TesterKit column | ATML equivalent |
|---|---|
| `TestRun` (`run_id`) | `TestResults` |
| `record_type='step'` | `TestGroup` |
| `vector_index` | (Conditions) |
| `measurements` view row (UNNESTed from the nested list) | `Data` |
| `UUT` (`uut_*`) | `UUT` |
| `measurement_outcome` | `OutcomeValue` |
| `limit_comparator` | `Comparator` |
| `uut_pin` | `uutPort` |
| `instrument_channel` | `instrumentPort` |

## See also

- [Models](models.md) — Pydantic model index + ERD
- [Event types](event-types.md) — the event-log payloads that source these rows
- [Query API](query-api.md) — how to select inputs and outputs by role and name in analysis
- [Measurement traceability](../../how-to/execution/traceability.md) — how the signal-path columns get populated
