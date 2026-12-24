# Traceability

A customer sends back unit PB-0040. You want to know what was measured, with which meter, by whom, and with which version of the test. This page shows where each answer is, and which answers TesterKit can't give.

> **Draft note, remove before publishing.** Checked on main `4cdfcd39`, run 2026-12-23. Outputs are trimmed to the lines that matter. The plan says there is no answer for "one bad meter"; the script below gives one from the saved files.

## One serial number

The **UUTs** screen lists every serial number, with its runs, passes and failures. In Python:

```python
# scripts/unit_history.py
from testerkit.queries import RunsQuery

with RunsQuery() as query:
    for run in reversed(query.list_recent(limit=50, serial="PB-0040")):
        print(f"{run.started_at:%Y-%m-%d %H:%M}", run.outcome, run.operator_id, run.git_commit)
```

```text
2026-12-23 03:10 failed ana 7916ac6e0ef9-dirty
2026-12-23 03:10 passed ana 7916ac6e0ef9-dirty
```

The unit failed once and then [passed on a retest](../fundamentals/what-makes-results-comparable.md#retry-retest-and-sweep). `-dirty` means that files had been changed and not committed, so this commit alone doesn't show what ran.

## What is saved with each run

You don't have to ask for these:

| Question | Where it is |
|---|---|
| What was measured, against which limits? | `testerkit show <run_id>` |
| Who, when, which bench? | The run in **Results**, or `testerkit show <run_id> -f html` |
| Which version of the tests? | The Git commit and branch, in the same report |
| Which settings? | `run_config.json` on the **Files** screen names every project file the run used, with a fingerprint (`content_hash`). The contents are kept under that fingerprint in `files/_sections/` in the data folder |
| Which instruments, and was calibration due? | `testerkit show <run_id> -f html`, in the table at the end |
| What was [answered before the run](production-runs.md#ask-for-more-than-a-serial-number), such as the room temperature? | `testerkit export <run_id> -f csv`, in columns that start with `run_input_` |
| Which Python and TesterKit? | `testerkit show <run_id> --env` |

So you can see the limits a run used even if somebody has changed them since, and [the result stays as it was judged](../fundamentals/what-makes-results-comparable.md#a-new-limit-doesnt-rejudge-old-results). Passwords and tokens are removed before the settings are saved, if their name says what they are (`password`, `api_key`).

## One bad meter

Meter DMM001 turns out to be broken, or comes back from [calibration](../fundamentals/how-far-to-trust-a-result.md#what-calibration-tells-you) out of tolerance. Which units did it measure? No screen or command answers this yet, but each run file names its instruments:

```python
# scripts/runs_with_instrument.py
import sys
from pathlib import Path

import pyarrow.parquet as pq

runs_dir, serial = Path(sys.argv[1]), sys.argv[2]
columns = ["record_type", "run_id", "run_started_at", "uut_serial_number", "run_outcome", "instruments"]

for file in sorted(runs_dir.rglob("*.parquet")):
    run = next(r for r in pq.read_table(file, columns=columns).to_pylist() if r["record_type"] == "run")
    for instrument in run["instruments"] or []:
        if instrument["serial_number"] == serial:
            print(run["run_id"][:13], f"{run['run_started_at']:%Y-%m-%d %H:%M}", run["uut_serial_number"], run["run_outcome"])
```

```bash
python scripts/runs_with_instrument.py data/runs DMM001
```

```text
97c9eb0a-5875 2026-12-23 10:10 PB-0040 failed
cefb6fb0-6522 2026-12-23 10:10 PB-0040 passed
```

Use your own [data folder](../fundamentals/where-your-data-goes.md#find-the-folder) in place of `data`. These times are in UTC. The list holds every run that connected the meter, whether or not it was used for a reading that mattered.

This works only if TesterKit knows the meter's serial number, from the [driver or an asset file](../set-up-the-bench/serial-numbers-and-calibration.md).

## Which software was installed

`--env` names the packages your `pyproject.toml` asks for, as you wrote them there. With no `pyproject.toml` the list is empty. The versions that were really installed are not saved with the run.

> **Don't use `testerkit sbom <run_id>` as proof.** It writes a software list in a standard format, but it lists what is installed **today**, not what the run used.

To be able to answer this later, commit a file with exact versions (`uv.lock`, or the output of `pip freeze`) next to your tests. The run's commit then leads to it.

## Good to know

- **Commit before you test.** Otherwise the commit on the run doesn't match what ran.
- **A dashboard is not proof of who tested.** The operator's name is whatever was typed.
- **A meter defined in `conftest.py` isn't recorded.** Define instruments in the station.
- **To link a reading to a pin and a specification,** see [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md).
- **TesterKit doesn't know what a unit is made of.** Which finished product holds which board isn't saved. Keep that list in the system that tracks your units.
- **Nothing here is signed.** Somebody with access to the data folder can change a file. Keep [a backup](keep-move-and-clean-up-data.md#back-up) they can't reach.

WAITS: issue 148. When `testerkit show` lists the answers given before the run, the table names it instead of the export.
