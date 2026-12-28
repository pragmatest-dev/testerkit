# Trace a unit

At the end you have the runs of one unit, and for each run the bench, the instruments, the code and the software. You need the unit's serial number and a project with saved runs. [Traceability](traceability.md) explains the facts themselves.

## Unit history

List the runs of a serial number:

```bash
testerkit runs --uut-serial-number SN001
```

```text
Run ID         Started                    UUT Serial  Project     Station   Outcome  Phase
------------------------------------------------------------------------------------------------
ccd21fef-cf70  2026-12-25T20:40:10-0700   SN001       buck-tests  bench_01  passed   production
```

The command shows the unit's latest runs; set `--limit` to see more. You can also filter by part number, lot, phase, outcome and station, for example with `--outcome failed`. `testerkit runs --help` lists the options.

In the operator UI, the [UUTs screen](../operator-ui/uuts.md) has one row for each serial number, with its part number, lot, number of runs, passed and failed runs, and last run. On the page of a run, the **UUT History** tab lists the newest 100 other runs with the same serial number and part number. A run without a part number lists those without one. The tab says when there are more.

In Python, give the serial number as `serial`. You get the latest 50 runs of the unit; set `limit` to get more:

```python
from testerkit.queries import RunsQuery

with RunsQuery() as runs:
    for run in runs.list_recent(serial="SN001"):
        print(run.run_id, run.started_at, run.outcome, run.git_commit)
```

## Run facts

Write a report of one run. The start of the run ID is enough:

```bash
testerkit show ccd21fef -f html
```

```text
Report generated: report_ccd21fef.html
```

The file is in the current folder; `-o` names another place. The report has the serial number, the operator, the station, the commit, the measurements with their limits, and the instruments with their calibration due dates. For a program, `-f json` also gives the pin, the connection and the instrument role of each measurement:

```json
{
  "measurement_name": "v_rail",
  "characteristic": "rail_3v3",
  "uut_pin": "TP_VOUT",
  "fixture_connection": "vout_measure",
  "instrument_role": "dmm",
  "instrument_channel": "1",
  "value": 3.31,
  "unit": "V",
  "outcome": "passed"
}
```

Some fields are left out here.

## Environment

Show the software the run was made with:

```bash
testerkit show ccd21fef --env
```

After the summary of the run, it prints:

```text
Environment:
  Python:    3.13.11
  OS:        Linux 6.18.58.1
  Machine:   x86_64
  TesterKit:    0.7.2
  Deps:      2

  Dependencies:
    pytest
    testerkit
```

The dependencies are the ones in the project's `pyproject.toml` at the time of the run. If the project has a lock file, a `Lockfile` line shows its fingerprint. Runs with the same fingerprint used the same lock file. It doesn't prove that the same packages were installed.

## Software list

`testerkit sbom` writes a list of software packages, called an SBOM, in the CycloneDX format. It needs the extra `testerkit[sbom]`:

```bash
testerkit sbom ccd21fef -o sbom.json
```

```text
SBOM written to sbom.json
```

**The packages in the list are the ones installed when you run this command, not when the run was made.** Only the versions of Python, TesterKit and the operating system, and the fingerprint of the lock file, come from the run. Create the list right after the run, in the same Python environment, and keep it.

## Related pages

- [UUTs screen](../operator-ui/uuts.md): the units you have tested.
- [Find a run](../analysis/find-a-run.md): other ways to search.
- [Reports](../analysis/reports.md): the formats of `testerkit show`.
- [Run configuration](run-configuration.md): the files and settings the run used.
