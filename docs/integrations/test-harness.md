# Use the test harness

At the end, your own Python program measures a unit under several conditions with TesterKit's limits and retries, and saves the run, without pytest. You need a [station file](../stations/stations.md), here `bench_01` with a supply `psu` and a multimeter `dmm`.

If you only want to save readings you already have, use the [results client](results-client.md). If you can use pytest, write a [test](../tests/tests.md): saving, stopping and [phase policies](../profiles/policies.md) are then done for you.

## Harness

The harness, `TestHarness`, calls a function once for each set of conditions. The run scope, `RunScope`, collects the results. Copy `save()` as it is: it writes the run file. The parts you change are `CONFIG`, `rail` and the lines that switch the supply on.

```python
# scripts/run_harness.py
import time

from testerkit import connect
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import Outcome
from testerkit.data.run_store import announce_run_file
from testerkit.execution.harness import TestHarness
from testerkit.execution.run_scope import RunScope

CONFIG = {
    "vectors": [{"vin": 4.5}, {"vin": 5.0}, {"vin": 5.5}],
    "limits": {"v_rail": {"low": 3.2, "high": 3.4, "unit": "V"}},
}


def save(scope):
    run = scope.finalize()
    data_dir = resolve_data_dir()
    announce_run_file(data_dir, ParquetBackend(data_dir=data_dir).save_test_run(run))
    return run


with connect("bench_01", mock=True) as station:
    psu, dmm = station.instrument("psu"), station.instrument("dmm")
    scope = RunScope("SN040", "bench_01", session_id=station.session_id, test_phase="development")
    harness = TestHarness(CONFIG, logger=scope, session_id=station.session_id)

    def rail(vector):
        psu.set_voltage(vector["vin"])
        time.sleep(0.5)
        return {"v_rail": dmm.measure_dc_voltage()}

    try:
        psu.set_voltage(4.5)
        psu.set_current_limit(0.5)
        psu.enable_output()
        harness.run_all(rail, step_name="rail_across_input")
    except BaseException:
        scope.record_external_outcome(Outcome.ABORTED)
        raise
    finally:
        psu.disable_output()
        run = save(scope)

print(run.outcome, run.run_id)
```

```bash
PYTHONPATH=. python scripts/run_harness.py
```

```text
passed 17cee289-8dfd-4634-b758-b0c281ec4252
```

**`mock=True` replaces the instruments with [mocks](../stations/mocks.md), which return the values in the station file.** Without `mock=True`, the script follows the project's [settings](../stations/mocks.md#whole-bench), and unless they ask for mocks it switches on the real supply: check the voltages, the current limit and the settling time for your board first. `connect` opens a [bench session](../runs/bench-sessions.md). With real instruments, `PYTHONPATH=.` is needed so that the station finds drivers in the project folder. On Windows, set the variable first.

## Vectors

Each entry under `vectors` is one set of conditions. For every combination of several lists, write:

```python
CONFIG = {"vectors": {"expand": "product", "vin": [4.5, 5.5], "load_a": [0.1, 0.5]}}
```

To repeat a vector that didn't pass, add `"retry": {"max_retries": 1}` to `CONFIG`. Every attempt is saved, and the last one decides: a good second attempt makes the vector, the step and the run `passed`, after an error or a reading outside its limit.

**An error in your function doesn't stop the loop.** The vector is saved as `errored`, and the next one starts, with the supply still on.

## Measurements

Your function returns the readings by name, as `rail` does. It can also `yield` pairs such as `"v_rail", 3.31`, or call `harness.verify("v_rail", 3.31)`.

Each reading is judged by the limit of that name in `CONFIG`. A reading without one is `done`: saved, not judged. `harness.measure` records a reading without judging it. Don't use `verify` from `testerkit` here. It doesn't see the limits in `CONFIG`, and saves the reading unjudged with a warning. A list or an array without names is saved as one output, [not checked](../reference/python-harness.md#harnessrun_with_retry).

## Saved run

`save()` ends the run, writes its file, and tells a running [background service](../data/background-services.md) about it, so that `testerkit runs` lists it. `testerkit show` prints, in part:

```text
  Outcome: passed

Step Results:
   0. rail_across_input: passed (3 measurements)

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=4.5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5.5
```

- **Keep the `except` block.** It marks the run `aborted` if an exception leaves the outer block, including before the harness starts. A harness step that raises records its own outcome before the exception propagates.
- **A killed process saves nothing and leaves the output on.**
- **`test_phase` is only a label.** No policy is checked.

## Related pages

- [Test harness reference](../reference/python-harness.md): every argument and method.
- [Use the bench from Python](../runs/use-the-bench.md): instruments in a script, without a run.
- [Outcomes](../runs/outcomes.md): what `errored`, `aborted` and `done` mean.
