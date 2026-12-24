# Data warehouse

Your company keeps its numbers in one place, such as Snowflake, BigQuery or Databricks, and wants the test results there too. This page is for whoever loads them. Only want to look at your results? Use the [Metrics screen](../analyze-results/yield-and-metrics.md) or [export a run](../analyze-results/export-results.md).

> **Draft note, remove before publishing.** The script ran on main `e48fa091` with pandas, 2026-12-23. The outputs shown are from an earlier run of the same script. Loading into a real warehouse was not tried.

## What you load

TesterKit saves each finished run as one [Parquet](https://parquet.apache.org/) file, a table format every warehouse can read:

```text
data/runs/runs/2026-12-23/20261223T101012Z_97c9eb0a_PB-0040.parquet
data/runs/2026-12-23/…                    runs saved by the results client
```

One file holds rows of three kinds. The column `record_type` says which:

| `record_type` | One row for | Holds |
|---|---|---|
| `run` | The run | Serial number, station, phase, outcome, instruments |
| `step` | Each step | Its measurements, if it has no sweep |
| `vector` | Each vector of a sweep | Its inputs and measurements |

Measurements are a **list inside** the step or vector row. Most tools want one row each, so unpack them first.

## Make two flat tables

This script reads every file it hasn't seen and writes one table of runs and one of measurements:

```python
# scripts/flatten_runs.py
import json
import sys
from pathlib import Path

import pandas as pd

runs_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
seen_file = out / "loaded.txt"
seen = set(seen_file.read_text().split()) if seen_file.exists() else set()
new = [f for f in sorted(runs_dir.rglob("*.parquet")) if f.name not in seen]
if not new:
    sys.exit("nothing new")

RUN_COLUMNS = [
    "run_id", "run_started_at", "run_ended_at", "run_outcome", "test_phase",
    "uut_serial_number", "uut_part_number", "station_definition", "sequence_id",
]


VALUE_COLUMNS = ["value_double", "value_int", "value_bool", "value_text", "value_timestamp", "value_json"]


def conditions(inputs):
    """One JSON text such as {"vin": 4.5}. Each input fills only the column of its own type."""
    found = {}
    for entry in inputs if inputs is not None else []:
        found[entry["name"]] = next((entry[c] for c in VALUE_COLUMNS if pd.notna(entry[c])), None)
    return json.dumps(found, default=str)


runs, measurements = [], []
for file in new:
    rows = pd.read_parquet(file)
    runs.append(rows.loc[rows.record_type == "run", RUN_COLUMNS])
    for row in rows[rows.record_type != "run"].to_dict("records"):
        for m in row["measurements"] if row["measurements"] is not None else []:
            measurements.append({
                "run_id": row["run_id"],
                "step_path": row["step_path"],
                "attempt": row["step_retry"],
                "conditions": conditions(row["inputs"]),
                **m,
            })

batch = pd.Timestamp.now(tz="UTC").strftime("%Y%m%dT%H%M%SZ")
for name, table in {"runs": pd.concat(runs), "measurements": pd.DataFrame(measurements)}.items():
    folder = out / name
    folder.mkdir(parents=True, exist_ok=True)
    table.to_parquet(folder / f"{batch}.parquet", index=False)
    print(name, len(table), "rows")
seen_file.write_text("\n".join(sorted(seen | {f.name for f in new})))
```

```bash
pip install pandas
python scripts/flatten_runs.py data/runs warehouse
```

```text
runs 11 rows
measurements 27 rows
```

Run it again and it says `nothing new`. The measurements look like this:

```text
run_id     step_path       attempt  conditions    name            value  unit  outcome
93c7db14…  output_voltage  0        {"vin": 4.5}  output_voltage  3.09   V     failed
93c7db14…  output_voltage  0        {"vin": 5.0}  output_voltage  3.29   V     passed
93c7db14…  input_current   0        {}            input_current   0.11   A     passed
```

Copy the files to your cloud storage, and load them with the warehouse's own Parquet import. Use `run_id` to join the two tables and to avoid loading a run twice. Start the script every hour or every night with the system's scheduler.

## Good to know

- **Load `test_phase` and filter on it.** Otherwise trial runs end up in your yield.
- **Every attempt is there.** With [retries](../build-tests/retries.md), a step has several rows. The highest `attempt` is the last one.
- **Times are in UTC.**
- **Read the files, never change them.** Let the warehouse work on copies.
- **Don't delete a file because it has been loaded.** TesterKit still needs it. See [Keep, move and clean up your data](../run-and-operate/keep-move-and-clean-up-data.md).
- **An upgrade can add columns.** Each file carries its `schema_version`. Name the columns you want, as the script does for runs.
- **Waveforms and images aren't in these files.** The run holds only a link to them.

All columns are in the [Parquet reference](../reference/data/parquet-schema.md).
