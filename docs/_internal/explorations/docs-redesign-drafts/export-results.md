# Export results

Use this page to give a run to someone who doesn't have TesterKit, or to open it in another program.

There are two commands. `testerkit show -f` makes a **report** for a person to read. `testerkit export` makes a **data file** for a program.

| You need | Command | Install first |
|---|---|---|
| A page for the browser | `testerkit show <run_id> -f html` | |
| A PDF to send or print | `testerkit show <run_id> -f pdf` | `testerkit[pdf]` |
| Excel, pandas or a BI tool | `testerkit export <run_id> -f csv` | |
| Your own program | `testerkit export <run_id> -f json` | |
| LabVIEW or DIAdem | `testerkit export <run_id> -f tdms` | `testerkit[tdms]` |
| MATLAB, or other scientific tools | `testerkit export <run_id> -f hdf5` | `testerkit[hdf5]` |
| Semiconductor test tools | `testerkit export <run_id> -f stdf` | `testerkit[stdf]` |
| Automotive tools that read MDF4 | `testerkit export <run_id> -f mdf4` | `testerkit[mdf4]` |

The last four together are `pip install "testerkit[all-exporters]"`. Get the run ID from `testerkit runs`.

## A report

```bash
testerkit show b436772a-6cf5 -f pdf -o reports/
```

```text
Report generated: reports/report_b436772a.pdf
```

It shows the unit, the station, the operator, the times, the phase, the git commit, and every reading with its limits.

### Your own layout

To put your logo on it, or to show the customer less, write a template. It's an HTML file with placeholders, in the [Jinja](https://jinja.palletsprojects.com/en/stable/templates/) language:

```html
<!-- reports/templates/customer.html -->
<h1>Certificate for {{ data.uut_serial_number }}</h1>
<p>Result: {{ data.outcome }}, {{ data.started_at | fmt_dt }} {{ report_tz }}</p>
<table>
{% for m in data.measurements %}
  <tr><td>{{ m.measurement_name }}</td><td>{{ m.value | fmt_value }} {{ m.unit or '' }}</td><td>{{ m.outcome }}</td></tr>
{% endfor %}
</table>
```

```bash
testerkit show b436772a-6cf5 -f pdf -t customer
```

This prints "Certificate for X4", then `v_rail 3.300 V passed` and `ripple 44.000 mV passed`. Run the command from your project folder, because that's where it looks for `reports/templates/`.

These fields are the ones you'll want most: `uut_part_number`, `uut_revision`, `uut_lot_number`, `operator_id`, `station_definition`, `test_phase`, `git_commit`, `total_measurements` and `failed_measurements`. A reading also has `step_name`, `limit_low` and `limit_high`.

## A table for Excel or pandas

```bash
testerkit export 0e88b66b-ad7f -f csv
```

```text
Matched run 0e88b66b-ad7f (10 events)
Exported: exports/csv/0e88b66b.csv
```

The file has one row for each reading, and Excel opens it. The conditions of a [sweep](../build-tests/sweeps.md) are in columns that start with `input_`, such as `input_load`. Things you noted with `observe` start with `output_`.

Use `export`, not `testerkit show -f csv`. That one leaves the conditions out.

To get many runs, pick them with the [Query API](../reference/data/query-api.md) and export each one:

```python
# export_failed.py
import subprocess
from pathlib import Path

import pandas as pd

from testerkit.queries import RunsQuery

for run in RunsQuery().list_recent(limit=50, part="PB-100", outcome="failed"):
    subprocess.run(["testerkit", "export", run.run_id, "-f", "csv", "-o", "failed"], check=True)

readings = pd.concat(pd.read_csv(file) for file in Path("failed").glob("*.csv"))
print(readings.groupby(["uut_serial_number", "measurement_name"])["value"].agg(["count", "max"]))
```

```text
                                    count    max
uut_serial_number measurement_name
PB-03             ripple                1  54.00
                  v_rail                1   3.32
PB-07             ripple                2  62.00
                  v_rail                2   3.29
```

A BI tool can read a folder of these files. To load everything into a data warehouse, use the run files themselves. They are Parquet, a table format most data tools open. See [Data warehouse](../connect-other-tools/data-warehouse.md) and the [file format](../reference/data/parquet-schema.md).

## What each format leaves out

No format holds everything. Check the row before you promise a file to someone.

| Format | Leaves out |
|---|---|
| Report (html, pdf) | The conditions of a sweep, observed values, waveforms, which step errored and why, skipped steps |
| csv | The outcome of the run and of each step, the part number, the instruments, waveforms. Steps with no reading aren't in it |
| json | The instruments, waveforms |
| tdms | Which attempt a reading belongs to |
| hdf5 | Steps that never started |
| stdf | Step outcomes, errors, the conditions of a sweep. STDF only knows one flat list of tests |
| mdf4 | The serial number, the run's outcome and the date. Keep the file name: it's the first 8 characters of the run ID |

The run stays complete in TesterKit, whatever you export.

## Good to know

- **A run without readings gives no csv file.** There's nothing to put in the rows. `json` still works.
- **With several units at once, export each run,** not the session. Each unit has its own run ID.
- **Runs sent from [LabVIEW, TestStand or a script](../connect-other-tools/results-from-other-tools.md)** can't be exported. Use a report, or the run file.
- **Times in a report are in your PC's time zone.** The report names it. `--utc` changes it.

WAITS: finding RES-1. **Don't publish the STDF row before this is fixed.** Today a failed reading, and a unit that failed, errored or was stopped, can read as passed in STDF tools.

WAITS: finding RES-2. Today, exporting a session with several units puts all readings under one serial number.

WAITS: finding RES-3. Today tdms, hdf5, stdf and mdf4 files land in a nested folder, such as `exports/tdms/exports/tdms/`, and the command says it found no file.

WAITS: finding RES-4. Today tdms, hdf5 and stdf stop with an error if the run had no station file, and hdf5 also if a test was retried.

WAITS: finding RES-10. Today the report's unit column is empty.

WAITS: issue 58. Until it's fixed, the report doesn't name the instruments or their calibration, so it can't serve as a calibration certificate. Then add them to the list of what the report shows.

WAITS: issue 68. Until it's fixed, STDF marks every run as production.

WAITS: issue 5. Today a report lists the readings of a retried test more than once.

WAITS: issue 37. Today the `retry` column is 0 for every attempt of a test without a sweep.
