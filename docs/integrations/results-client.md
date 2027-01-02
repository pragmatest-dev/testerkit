# Results client

The results client is a Python class, `TesterKitClient`, that saves a [run](../runs/runs.md) your own program describes. For example, a script takes the readings of a LabVIEW test and saves them with the serial number of the unit.

The tests stay where they are. Their results are then in the same lists, reports and [metrics](../analysis/metrics.md) as those of your TesterKit tests. Tests that pytest runs don't need the client: TesterKit [saves them by itself](../get-started/existing-pytest-project.md).

## Results client

This script saves one run of a board with two supply rails:

```python
# scripts/record_board.py
from testerkit import TesterKitClient

run = TesterKitClient().start_run(
    uut_serial_number="SN001",
    station_definition="labview_bench",
    test_phase="production",
)
with run.step("rails") as step:
    step.verify("v_3v3", 3.31, unit="V", low=3.2, high=3.4)
    step.verify("v_5v0", 5.60, unit="V", low=4.75, high=5.25)

saved = run.finish()
print(saved.outcome, saved.run_id)
```

```text
failed da1a1d56-7ba9-453d-9590-c49686645936
```

`uut_serial_number` is the serial number of the unit under test (UUT). `station_definition` names the test bench. It can be any name: no [station file](../stations/stations.md) is needed. The run also saves the name of the computer the script runs on, as `station_hostname`. The readings are typed in here; your script takes them from the other program.

The run goes into the [data directory](../data/data-directory.md) of the project you start the script in. `testerkit show da1a1d56` prints it, here in part:

```text
  Outcome: failed

Step Results:
   0. rails: failed (2 measurements)

Measurements:
  v_3v3: 3.31 V [passed]  limit 3.2 to 3.4
  v_5v0: 5.6 V [failed]  limit 4.75 to 5.25
```

The [`11-querying-data` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/11-querying-data) fills a project with several runs this way, in `examples/11-querying-data/scripts/seed_runs.py`.

## Run builder

`start_run()` returns a run builder, an object you add results to. It follows the levels of the [data model](../data/data-model.md):

| Call | Adds |
|---|---|
| `run.step("rails")` | a step, open for the length of the `with` block |
| `step.vector(load_a=0.5)` | a vector: one set of conditions in the step, also a `with` block |
| `step.verify(...)`, `vector.verify(...)` | a measurement, judged against the limits in the call |
| `step.measure(...)`, `vector.measure(...)` | a measurement that isn't judged |
| `step.fail("smoke seen")`, `step.skip("no fixture")` | an outcome that no reading gives, with a reason |

**An exception that leaves a step or vector is saved on it**, with its text: a failed `assert` as `failed`, any other error as `errored`, as in a test. Ctrl-C or `SystemExit` leaves it `terminated`.

**`verify` judges the reading at once, against the limits in the call.** `low` and `high` are part of the allowed range, and you can give only one of them. The measurement is then `passed` or `failed`. A `failed` reading doesn't stop your program, as it does end a test. `measure` only records: a limit there is an error that names `verify`.

- **Without a limit** a reading is `done`: saved, not judged, with either method. `None` without a limit has no outcome.
- **With a limit and `None` as the value** it is `errored`, because there is nothing to judge.

The worst measurement decides the outcome of the step, and the worst step that of the run. A step or run in which nothing was judged is `done`. `skip` replaces the outcome the step has so far, also `failed`, so call it only in a step without readings. [Outcomes](../runs/outcomes.md) has the order.

## Saved on finish

**Nothing is saved until you call `run.finish()` or `run.abort()`.** A script that stops before that leaves no run. The [operator UI](../operator-ui/tour.md) can't show the run while it is being built either.

`run.abort("meter did not answer")` saves what was added so far as an `aborted` run, with that reason. Call it when an error interrupts the script. If you call `finish()` after an error instead, the step that the error left is `errored`, but readings you did not take are missing. [Record runs from another tool](record-external-runs.md#finish-and-abort) shows how to catch this.

A computer that sends its data to a server with `testerkit forward` sends these runs too. [Manage data](../data/manage-data.md) says what that means after an upgrade from TesterKit 0.7.

## Phase label

`test_phase` says which [phase](../profiles/phases.md) the run belongs to, such as production. Without it, the run is saved as `development`.

Here the phase is only a label. The [policies](../profiles/policies.md) of the phase, such as requiring a serial number, are not checked, because the steps already happened somewhere else. A phase that isn't in `testerkit.yaml` is saved as you wrote it, with a warning:

```text
UserWarning: phase 'prodution' is not in testerkit.yaml: default policies apply (did you mean 'production'?)
```

## Client limits

- **The run starts when you call `start_run()`.** You can't give another time, so old results get today's date.
- **A measurement is a number.** A text such as `"PASS"` is an error, one such as `"3.3"` is converted, and there is no call for a waveform or a file.
- **Limits come from the call only.** The limits in your sequences, profiles and parts are not used.
- **A limit that can't judge a value is an error.** `verify("v_3v3", 5.0, nominal=3.3)` records the reading as `errored` and raises `ConfigError`. Write `low` or `high`, or add `comparator="EQ"` or `"NE"` to `nominal`. It is the same rule as for [`verify`](../reference/python-verbs.md#verify) in a test.
- **There are no [events](../data/events.md).** `testerkit export` needs them and finds nothing for these runs. `testerkit show <run id> -f csv` works.
- **The project and the git commit come from the folder you start the script in.** Outside a TesterKit project the run has no project name, and outside a git repository no commit. The computer's name is always saved.

## Related pages

- [Record runs from another tool](record-external-runs.md): a script that also survives an error.
- [Results client reference](../reference/python-client.md): every method and argument.
- [Phases](../profiles/phases.md): what a phase is for.
- [Test harness](test-harness.md): let TesterKit loop, judge and retry in your own program.
