# Run file

TesterKit saves each [run](../runs/runs.md) in one [Parquet](https://parquet.apache.org/docs/overview/) file, a table format that many programs and languages can read. [Data model](../data/data-model.md) explains runs, steps, vectors and measurements.

Read these files, but don't change them. For a script on this computer, the [query classes](../analysis/query-from-python.md) are shorter.

## File name

```text
data/runs/2026-12-26/20261226T082802Z_ec0b3300_SN002.parquet
```

`data` is the project's [data directory](../data/data-directory.md). The folder is the date of the run, and the name has its start time, the first eight characters of its ID and the serial number. Date and time are in UTC. A run without a serial number has a name that ends after the ID. A character that isn't possible in a file name, such as `/`, is replaced with `_` in the name, and a very long serial number is cut there; the serial number inside the file is unchanged.

TesterKit 0.7 and earlier saved the runs of `pytest` in `data/runs/runs/`, again in a folder for each date. Those files stay where they are, and TesterKit still reads them. To get every run, search `data/runs` with all its subfolders.

## Row kinds

The column `record_type` says what a row is:

| `record_type` | One row for | Own values |
|---|---|---|
| `run` | the run | its outcome and message, the instruments and the parameters of the sequence |
| `step` | each attempt of a step | its times, outcome, message, inputs, outputs and measurements |
| `vector` | each [vector](../data/data-model.md#vector), one set of conditions of a step, such as `vin` = 4.5 V | the same, for these conditions |

The readings of a test with a [sweep](../tests/sweeps.md) of its own are on its `vector` rows, and its `step` row has none. Any other test has them on its `step` row, also in a swept class. Read both kinds to get all readings. A step that was planned but didn't run has a row with an empty `step_outcome`. The order of the rows isn't fixed by their kind: use `step_index`, `step_retry` and `vector_index`.

## Run columns

These have the same value on every row of the file. A column without a type is text. A fact that wasn't known is empty.

| Columns | What they hold |
|---|---|
| `run_id`, `session_id` | the IDs of the run and its [session](../data/sessions.md) |
| `run_started_at`, `run_ended_at` | start and end (time in UTC, microseconds) |
| `run_outcome`, `run_message` | the [outcome](../runs/outcomes.md), and the reason if there is one |
| `site_index` (int64), `site_name` | the [site](../fixtures/sites.md), counted from 0 |
| `uut_serial_number`, `uut_part_number`, `uut_revision`, `uut_lot_number` | the [unit](../runs/unit-identity.md) |
| `uut_identity_source` | where its identity came from: `reported`, `operator`, `agent_relayed`, `agent` or `config`; `entered` in runs saved by 0.7 |
| `part_definition`, `part_name`, `part_revision` | the [part](../parts/parts.md) file |
| `station_definition`, `station_name`, `station_location`, `station_manufacturer`, `station_model` | the [station](../stations/stations.md) file |
| `station_serial_number` | the station's [asset](../stations/assets.md) |
| `station_hostname`, `machine_id` | the computer: its name, and a random ID that TesterKit makes once for each computer and keeps outside the data directory |
| `station_timezone`, `station_utc_offset_minutes` (int32) | its [time zone](../data/time-zones.md) |
| `fixture_definition`, `fixture_serial_number`, `fixture_manufacturer`, `fixture_model` | the [test fixture](../fixtures/fixtures.md) |
| `operator_id`, `operator_name` | the operator |
| `project_name`, `sequence_id`, `profile_id`, `test_phase` | the project, [sequence](../sequences/sequences.md), [profile](../profiles/profiles.md) and [phase](../profiles/phases.md) |
| `run_rehearsal` | `true` for a [rehearsal](../profiles/rehearsals.md), empty for every other run. A rehearsal doesn't count, though its `test_phase` names the phase |
| `config_hash` | a checksum of the [run configuration](run-config-file.md); two runs with the same one used the same configuration |
| `run_config_uri` | the address of the run's [`run_config.yaml`](run-config-file.md) |
| `git_commit`, `git_branch`, `git_remote` | the version of the project; `-dirty` after the commit means that there were changes not committed |
| `python_version`, `testerkit_version`, `env_fingerprint` | the software |

## Step columns

| Columns | What they hold |
|---|---|
| `step_name`, `step_index` (int64), `step_path` | the name, the position from 0, and the path through [called sequences](../sequences/called-sequences.md) |
| `step_type`, `step_target` | the type of step and what it ran |
| `step_section` | the list of the sequence: `setup`, `main` (the `steps` list) or `cleanup` |
| `step_markers` | the [marks](../sequences/marks.md) |
| `step_retry` (int64) | the attempt, from 0 |
| `step_started_at`, `step_ended_at` | start and end (time in UTC) |
| `step_outcome`, `step_message` | the outcome, and the reason if there is one |
| `vector_index`, `vector_outer_index`, `vector_retry` (int64) | the position of the vector, of the outer loop, and its attempt; on `step` rows, only `vector_outer_index` can be filled, for a test in a swept class |
| `vector_started_at`, `vector_ended_at`, `vector_outcome`, `vector_message` | the same facts for the vector |

## Measurement columns

The column `measurements` is a list. Each entry is one [measurement](../tests/measurements.md):

| Field | What it holds |
|---|---|
| `name`, `value` (double), `unit` | the reading |
| `outcome` | `passed`, `failed`, `errored` for an empty reading or a limit that can't judge it, or `done` for a reading that wasn't judged |
| `measured_at` | when it was taken (time in UTC) |
| `limit_low`, `limit_high`, `limit_nominal` (double), `limit_comparator` | the [limit](../limits/limits.md) it was compared with |
| `characteristic`, `spec_ref` | the [specified property](../parts/characteristics.md) and the reference to its source |
| `uut_pin`, `fixture_connection`, `instrument_role`, `instrument_channel` | the [connection](../fixtures/connections.md) it was taken through |

## Nested values

The columns `inputs` and `outputs` are lists of named values. Each entry has a `name`, a `unit`, a `uut_pin`, a `source_method` and a `value_type`, which says which field holds the value. `source_method` says who or what [gave the value](../ai-agents/agent-runs.md#values-from-an-assistant): `operator`, `agent_relayed`, `agent`, `auto_answer`, `code` or `config`.

| `value_type` | Field |
|---|---|
| `int` | `value_int`, or `value_str` for a number that doesn't fit in 64 bits |
| `float` | `value_float` |
| `bool` | `value_bool` |
| `str` | `value_str` |
| `datetime` | `value_datetime` |
| `uri` | `value_str`, a link to a [channel](channels-schema.md) or a [file](files-schema.md) |
| `list[float]`, `list[list[float]]` and the like, `list`, `dict` | `value_json` |
| `other:<type>` | `value_str`, the value as text |

`value_type` is the type as Python writes it. A `float` has 64 bits here; some data tools use the word for 32 bits. A list of one type says which, such as `list[int]` or `list[str]`; a list of mixed values, or an empty one, is `list`.

JSON has no `NaN` and no infinity. In `value_json`, such a number is `{"$numberDouble": "NaN"}`, with `"Infinity"` or `"-Infinity"` for the others.

`value_int` is a signed 64-bit integer, from -2⁶³ to 2⁶³ - 1. A whole number outside that range, such as the register value `0xFFFFFFFFFFFFFFFF`, leaves `value_int` empty and is written as its decimal digits in `value_str`, still with the type `int`. So read `value_int`, and when it is empty, `value_str`:

```python
def whole_number(entry):
    if entry["value_int"] is not None:
        return entry["value_int"]
    return int(entry["value_str"])
```

In `value_json`, such a number is a plain number with all its digits.

The column `instruments` is a list. The `run` row has every instrument the run connected, the other rows those the step used:

| Field | What it holds |
|---|---|
| `role`, `definition`, `driver` | what the [station file](station-file.md) says |
| `resource_name`, `protocol` | its [address](../stations/addresses.md) |
| `manufacturer`, `model`, `serial_number`, `firmware`, `identity_source` | its identity and where that came from |
| `cal_last`, `cal_due`, `cal_certificate`, `cal_lab`, `cal_source` | its [calibration](../stations/calibration.md) |
| `mocked`, `connected` (bool) | whether it was a [mock](../stations/mocks.md), and whether it was connected |

## Reading the file

This script uses [PyArrow](https://arrow.apache.org/docs/python/parquet/index.html), which is installed with TesterKit. Run it in the project folder:

```python
# scripts/read_run_file.py
from pathlib import Path

import pyarrow.parquet as pq

path = sorted(Path("data/runs").glob("*/*_SN002.parquet"))[-1]

for row in pq.read_table(path).to_pylist():
    conditions = {i["name"]: i["value_float"] for i in row["inputs"] or []}
    for m in row["measurements"] or []:
        print(row["step_name"], conditions, m["name"], m["value"], m["unit"], m["outcome"])
```

```text
rail_across_input {'vin': 4.5} v_rail 3.17 V failed
rail_across_input {'vin': 5.0} v_rail 3.31 V passed
rail_across_input {'vin': 5.5} v_rail 3.31 V passed
ripple {} ripple 31.999666889249934 mV passed
idle_current {} i_idle 0.05 A passed
```

A list can be empty or missing, so the script has `or []`. It reads only decimal conditions; look at `value_type` for the others.

The file's metadata has the version of this layout, `schema_version`, and `environment_json`, the software that was installed. A file from an older version of TesterKit may lack columns that were added later.
