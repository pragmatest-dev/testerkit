# Record runs from another tool

On this page you write a script that saves the results of another program as a TesterKit [run](../runs/runs.md), and keeps the readings it has when an error stops it. You need a [project](../configuration/projects.md) with the phase `production` [set up](../profiles/set-up-a-phase.md), and you should know what the [results client](results-client.md) is.

## Run

Save this script in the project:

```python
# scripts/record_run.py
from testerkit import TesterKitClient

client = TesterKitClient()
run = client.start_run(
    uut_serial_number="SN001",
    station_definition="labview_bench",
    uut_part_number="PB-100",
    test_phase="production",
)
try:
    with run.step("rails") as step:
        step.measure("v_3v3", 3.31, unit="V", low=3.2, high=3.4)
        step.measure("v_5v0", 5.60, unit="V", low=4.75, high=5.25)
    with run.step("load_sweep") as step:
        for load, reading in [(0.1, 3.31), (0.5, 3.29), (1.0, 3.25)]:
            with step.vector(load_a=load) as vector:
                vector.measure("v_3v3", reading, unit="V", low=3.2, high=3.4)
except BaseException as error:
    run.abort(f"{type(error).__name__}: {error}")
    raise

saved = run.finish()
print(saved.outcome, saved.run_id)
```

The readings are typed in, so the script reaches no instrument. Replace the serial number, the readings and the limits with your own. Start it in the project folder:

```bash
python scripts/record_run.py
```

```text
failed 8651787a-fef7-4b1d-90b0-20c1b37aada5
```

It prints the outcome and the run ID. `failed` is right here: 5.60 V is above the limit of 5.25 V.

Don't use the client in a test that `pytest` runs. TesterKit already saves a run for it, and the client would save a second one. Use [`verify` or `measure`](../tests/measurements.md) there.

## Steps and measurements

Look at the run with the start of its ID:

```bash
testerkit show 8651787a
```

```text
Step Results:
   0. rails: failed (2 measurements)
   1. load_sweep: passed (3 measurements)

Measurements:
  v_3v3: 3.31 V [passed]  limit 3.2 to 3.4
  v_5v0: 5.6 V [failed]  limit 4.75 to 5.25
  v_3v3: 3.31 V [passed]  limit 3.2 to 3.4  at load_a=0.1
  v_3v3: 3.29 V [passed]  limit 3.2 to 3.4  at load_a=0.5
  v_3v3: 3.25 V [passed]  limit 3.2 to 3.4  at load_a=1
```

- Use one step for each test of the other program, and the same step and measurement names every time. Readings are [compared](../analysis/comparable-results.md) by these names.
- Use `step.vector()` when a reading was taken under a condition, here the load current `load_a`.

## Finish and abort

**The run is saved by `finish()` or `abort()`, and not before.** With the `except` block, a Python error or Ctrl-C saves the run as `aborted`, with the readings so far and the error as the reason. This is such a run, from a script whose meter failed at the second reading:

```text
  Outcome: aborted

Step Results:
   0. rails: errored (1 measurements)

Measurements:
  v_3v3: 3.31 V [passed]  limit 3.2 to 3.4
```

`raise` still shows you the error. `testerkit runs --json` has the reason in `message`.

Call `finish()` after the step's block, as above, and not in a `finally` block. A `finally` inside the step's block runs before the step has seen an error that is on its way out, so the run can be saved as `passed`. A `finally` around the block saves the run above as `errored`, not `aborted`, and without the reason on the run, and an error between two steps leaves it `passed`.

If the process is killed or the power fails, nothing is saved. Keep the other program's own result file until you see the run in `testerkit runs`.

## Other languages

The client is Python only, and TesterKit has no HTTP address that receives a result: `POST /api/runs` starts a test. Have the other program write a file, and read it with a script. For example:

```json
{
  "serial": "SN006",
  "station": "labview_bench",
  "part_number": "PB-100",
  "steps": {
    "rails": [
      {"name": "v_3v3", "value": 3.31, "unit": "V", "low": 3.2, "high": 3.4},
      {"name": "v_5v0", "value": 5.60, "unit": "V", "low": 4.75, "high": 5.25}
    ]
  }
}
```

```python
# scripts/save_result.py
import json
import sys

from testerkit import TesterKitClient

with open(sys.argv[1]) as file:
    result = json.load(file)

run = TesterKitClient().start_run(
    uut_serial_number=result["serial"],
    station_definition=result["station"],
    uut_part_number=result.get("part_number"),
    test_phase="production",
)
try:
    for name, readings in result["steps"].items():
        with run.step(name) as step:
            for reading in readings:
                step.measure(**reading)
except BaseException as error:
    run.abort(f"{type(error).__name__}: {error}")
    raise

saved = run.finish()
print(saved.outcome, saved.run_id)
```

```bash
python scripts/save_result.py result.json
```

```text
failed 4d0c6902-1bca-4e6b-a577-a2fa7f8432f3
```

Write `null` for a reading that is missing. With a limit, it is saved as `errored`, and so is the run. A [limit that can't judge a value](results-client.md#client-limits), such as `nominal` alone, stops the script: the run is saved as `aborted`, with the readings up to that one. Start the script from the other program as a command, with the project folder as the working directory, also for units that failed.

## Related pages

- [Find a run](../analysis/find-a-run.md): list and open the runs you saved.
- [Results client reference](../reference/python-client.md): every method and argument.
- [External systems](external-systems.md): the other direction, from TesterKit to another system.
