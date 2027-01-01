# Load runs into a data warehouse

At the end, one day of runs is in two flat tables, one of runs and one of measurements, that a data warehouse can import. You need a project with saved runs. To look at results, you don't need this: use [Metrics](../analysis/metrics.md) or [export a run](../analysis/exports.md).

## Run files

Each finished [run](../runs/runs.md) is one [Parquet](https://parquet.apache.org/docs/) file, a table format that warehouses and data tools read. The files are yours: their format is documented, and you can copy and read them without TesterKit. Leave the originals unchanged.

They are in the project's [data directory](../data/data-directory.md), in a folder for each day, in UTC:

```text
data/runs/2026-12-26/20261226T080745Z_da1a1d56_SN001.parquet
data/runs/2026-12-26/20261226T080859Z_b33bb724_SN005.parquet
```

The name has the start time, the start of the run ID, and the serial number if there is one. Search `data/runs` with all its subfolders: TesterKit 0.7 and earlier saved the runs of `pytest` in `data/runs/runs`.

## File layout

A file has rows of different kinds. `record_type` tells them apart:

| `record_type` | One row for each | Holds |
|---|---|---|
| `run` | run | all instruments of the run, and the run's own inputs |
| `step` | step | the measurements taken outside a vector |
| `vector` | set of conditions in a step | its conditions, in `inputs`, and its measurements |

Every row repeats the run's own columns, such as the serial number, the phase and the outcome. `measurements` and `inputs` are lists inside a row. An entry in `inputs` has its value in one of several columns, such as `value_float` for a number with decimals.

[Run file](../reference/run-file.md) lists all columns.

## Load

This script takes the measurements out of the lists. It needs `pip install pandas`:

```python
# scripts/flatten_runs.py
import json
import sys
from pathlib import Path

import pandas as pd

runs_dir, day, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])

RUN_COLUMNS = [
    "run_id", "run_started_at", "run_ended_at", "run_outcome", "test_phase", "run_rehearsal",
    "uut_serial_number", "uut_part_number", "station_definition",
]
VALUE_COLUMNS = ["value_float", "value_int", "value_bool", "value_str", "value_datetime", "value_json"]


def conditions(inputs):
    found = {}
    for entry in inputs:
        values = [entry[column] for column in VALUE_COLUMNS if pd.notna(entry[column])]
        found[entry["name"]] = values[0] if values else None
    return json.dumps(found, default=str)


runs, measurements = [], []
for file in sorted(runs_dir.rglob(f"{day}/*.parquet")):
    rows = pd.read_parquet(file)
    runs.append(rows[rows["record_type"] == "run"].reindex(columns=RUN_COLUMNS))  # an older file can lack a column
    for row in rows[rows["record_type"] != "run"].to_dict("records"):
        for measurement in row["measurements"]:
            measurements.append({
                "run_id": row["run_id"],
                "step_path": row["step_path"],
                "step_target": row.get("step_target"),  # an older file can lack it
                "step_retry": row["step_retry"],
                "vector_index": row["vector_index"],
                "vector_retry": row["vector_retry"],
                "conditions": conditions(row["inputs"]),
                **measurement,
            })

out.mkdir(parents=True, exist_ok=True)
for name, table in {"runs": pd.concat(runs), "measurements": pd.DataFrame(measurements)}.items():
    table.to_parquet(out / f"{name}_{day}.parquet", index=False)
    print(name, len(table), "rows")
```

```bash
python scripts/flatten_runs.py data/runs 2026-12-26 warehouse
```

```text
runs 13 rows
measurements 30 rows
```

It writes `runs_2026-12-26.parquet` and `measurements_2026-12-26.parquet` to `warehouse/`. If no run was saved that day, the script stops with `No objects to concatenate`. Some columns of the measurements:

```text
run_id     step_path          vector_index  conditions     name    value  unit  outcome
b33bb724…  rail_within_spec                 {}             v_rail  3.31   V     passed
b33bb724…  rail_across_input  0             {"vin": 4.5}   v_rail  3.31   V     passed
b33bb724…  rail_across_input  1             {"vin": 5.0}   v_rail  3.31   V     passed
```

Import both files with your warehouse's Parquet import. `run_id` joins them.

- **Load a day when its last run has finished.** A run belongs to the day it started, in UTC. If you repeat a day, replace its rows, so that no run is there twice.
- **Keep `test_phase` and `run_rehearsal`.** Without them, development runs and [rehearsals](../profiles/rehearsals.md) can't be told from production runs. Leave out the runs whose `run_rehearsal` is true when you calculate a yield.
- **Every attempt is there.** For a [retried](../tests/retries.md) step, the highest `step_retry` is the last attempt; for runs of the [test harness](test-harness.md), the highest `vector_retry`.
- **Waveforms and attached files aren't.** A run file has only links to them, in `outputs`.

## Schema versions

Each file says which version of the format it has:

```bash
python -c "import sys, pyarrow.parquet as pq; print(pq.read_schema(sys.argv[1]).metadata[b'schema_version'])" data/runs/2026-12-26/20261226T080745Z_da1a1d56_SN001.parquet
```

```text
b'0.3'
```

Version `0.2` is what TesterKit 0.7 wrote. It has other names for some fields, such as `value_double` for `value_float` and `timestamp` for `measured_at`, so this script reads version `0.3` only. TesterKit itself reads both.

Files of one version can still differ, because a newer TesterKit may add columns. A program that reads several files at once must match the columns by name: `union_by_name=true` in DuckDB, `mergeSchema` in Spark.

Check the version in your loader, and stop at one you haven't tested. [Upgrades](../deployment/upgrades.md) says what to do with older files in TesterKit.

## Related pages

- [Data stores](../data/data-stores.md): what else TesterKit saves, and where.
- [Run file](../reference/run-file.md): every column.
- [External systems](external-systems.md): send each run as soon as it is finished.
