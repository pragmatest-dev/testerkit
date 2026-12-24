# Results from LabVIEW, TestStand and scripts

Your tests already run somewhere else, and you want their results in the same place as the rest. A short Python script can save them, and they show up in the same lists, screens and metrics.

You don't have to move the tests. If they're written in Python already, look at [Add it to an existing pytest project](../get-started/existing-pytest-project.md) first: it records more.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Save a result

```python
from testerkit import TesterKitClient

run = TesterKitClient().start_run(
    uut_serial="SN12345", station_definition="labview_bench", test_phase="production"
)
with run.step("rails") as step:
    step.measure("v_3v3", 3.31, unit="V", low=3.2, high=3.4)
    step.measure("v_5v0", 5.60, unit="V", low=4.75, high=5.25)
run.finish()
```

TesterKit judges each reading against the limits you give it. `testerkit show` prints:

```text
  UUT Serial: SN12345
  Station: labview_bench
  Outcome: failed

Step Results:
   0. rails: failed (2 measurements)

Measurements:
  v_3v3: 3.31 V [passed]  limit 3.2 to 3.4
  v_5v0: 5.6 V [failed]  limit 4.75 to 5.25
```

> **Nothing is saved until `finish()`.** If the script crashes before that line, there is no run at all. `run.abort()` in place of `finish()` saves what you have so far, and the run says **aborted**.

## From another program

Let the other program write a file, and let one Python script read it. Then neither has to know much about the other, and the file is still there if something goes wrong.

```json
{
  "serial": "SN12345",
  "station": "labview_bench",
  "part_number": "PB-100",
  "operator": "ana",
  "steps": {
    "rails": [
      {"name": "v_3v3", "value": 3.31, "unit": "V", "low": 3.2, "high": 3.4},
      {"name": "v_5v0", "value": 5.60, "unit": "V", "low": 4.75, "high": 5.25}
    ],
    "idle": [
      {"name": "i_idle", "value": 0.042, "unit": "A", "high": 0.1}
    ]
  }
}
```

```python
# save_result.py
import json
import sys

from testerkit import TesterKitClient

with open(sys.argv[1]) as f:
    result = json.load(f)

run = TesterKitClient().start_run(
    uut_serial=result["serial"],
    station_definition=result["station"],
    uut_part_number=result.get("part_number"),
    operator=result.get("operator"),
    test_phase="production",
)
for name, readings in result["steps"].items():
    with run.step(name) as step:
        if not readings:
            step.fail("no readings")
        for r in readings:
            if r["value"] is None:
                step.fail(f"{r['name']}: no reading")
            else:
                step.measure(**r)

saved = run.finish()
print(saved.outcome, saved.id)
```

```bash
python save_result.py result.json
```

```text
failed c148fea9-3938-4616-a66b-0c337ed78f16
```

Run it in your project folder, so the result goes to that project's [data folder](../fundamentals/where-your-data-goes.md#find-the-folder).

- **LabVIEW:** write the JSON file at the end of the test, then call the script with System Exec.
- **TestStand:** do the same in a step that runs whatever the result was, so that failed units are saved too.
- **C# or anything else:** start the script as you would any other program.

There is no web address to send a result to. `POST /api/runs` starts a run; it doesn't accept one.

The script was run with the file shown. It has not been tried from LabVIEW or TestStand.

Keep the JSON files until you've seen the runs in TesterKit. They're your second copy.

## When a reading goes wrong

> **A script that breaks halfway can save a pass.** If the meter fails after the first good reading and your code still calls `finish()`, TesterKit knows only about the good reading, and the run is saved as **passed**. Say that the step failed.

```python
try:
    with run.step("rails") as step:
        try:
            step.measure("v_3v3", read_meter(), unit="V", low=3.2, high=3.4)
        except Exception as error:
            step.fail(f"{type(error).__name__}: {error}")
            raise
finally:
    run.finish()
```

It counts as a failed unit, although the bench was at fault. This client has no way to save a step as errored.

**An empty reading isn't judged either.** `measure("v_3v3", None, low=3.2, high=3.4)` saves no verdict. The run then takes its outcome from the other readings, and if there are none it says `RUNNING` for good. `save_result.py` calls `step.fail` for these.

## Readings at several conditions

Give each set of conditions its own vector:

```python
with run.step("load_sweep") as step:
    for amps in (0.1, 0.5, 1.0):
        with step.vector(load=amps) as vector:
            vector.measure("v_3v3", measure_at(amps), unit="V", low=3.2, high=3.4)
```

```text
  v_3v3: 3.308 V [passed]  limit 3.2 to 3.4  at load=0.1
```

## Good to know

- **Give a range or a one-sided limit.** `nominal` alone doesn't say how far off a reading may be. Today every value then passes.
- **The run is dated when you send it.** You can't give an earlier date, so old results loaded today look like today's.
- **Say which [phase](../fundamentals/phases.md) the results belong to.** Leave `test_phase` out and the run is saved as `development`, which doesn't count. A name that isn't in `testerkit.yaml` gives a warning. `test_phase="production"` is only a label here. TesterKit wasn't there for the test, so it checks nothing: no serial, no calibration, no committed files.
- **Only numbers are judged.** Waveforms, images and text answers have no place in this client.
- **These runs are never uploaded** by `testerkit forward`. To move them, [copy the data folder](../run-and-operate/keep-move-and-clean-up-data.md#move-to-a-new-pc-or-bring-benches-together).
- **All arguments** are in the [client reference](../reference/runtime/client.md).

## Move over a piece at a time

Run both for a while. Save the old tool's results with this script, rewrite one test for TesterKit, and compare the readings for the same units. When they agree, do the next.

WAITS: Y229. Once the first step has started there will always be a run, also when the script crashes. The box "Nothing is saved until `finish()`" goes then.

WAITS: the limits rule (Y230). A number with only `nominal` will be an error.
