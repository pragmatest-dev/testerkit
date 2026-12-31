# Flaky tests

At the end you have a list of the tests that passed only after a retry, with the outcome of each attempt and its error message, if it has one. You need saved runs of tests with a [retry](../tests/retries.md), a setting that runs a test again when it went wrong. Without that setting, TesterKit repeats nothing.

A run is `passed` if the last attempt of each step passed. The list of runs therefore doesn't show which of them needed a second try.

## Retried steps

`testerkit show` prints every attempt of a step. This run of a power board passed, but the ripple on its supply rail was over the limit the first time. The output is shortened, and the readings were made without real instruments:

```bash
testerkit show e222bd09-eaa3
```

```text
  Outcome: passed

Step Results:
   0. rail_across_input: passed (3 measurements)
   1. ripple: failed (1 measurements)
   1. ripple: passed (1 measurements)
   2. idle_current: passed (1 measurements)

Measurements:
  ripple: 51.2 mV [failed]  limit <= 50
  ripple: 32 mV [passed]  limit <= 50
```

On the [run page](../operator-ui/run-page.md), the **Steps** tab also has a row for each attempt.

## Script

To search many runs, use the [Query API](../reference/python-queries.md), the Python functions that read saved results. This script looks through the latest 200 runs of one part number. Replace `PB-100` with yours:

```python
# flaky_tests.py
from collections import defaultdict

from testerkit.queries import RunsQuery, StepsQuery

with RunsQuery() as runs, StepsQuery() as steps:
    for run in runs.list_recent(limit=200, uut_part_number="PB-100"):
        attempts = defaultdict(list)
        for step in steps.list_for_run(run.run_id):  # attempts come in order
            attempts[step.step_path, step.step_target, step.vector_outer_index].append(step)
        for (name, _, _), tries in attempts.items():
            if len(tries) > 1 and tries[-1].outcome == "passed":
                print(run.run_id[:13], run.uut_serial_number, name)
                for step in tries:
                    print("   ", step.outcome, step.message or "")
```

`attempts` collects the attempts of each step, in the order they ran. A step is printed if it has more than one and the last one passed. `step_target` names what a step ran, which keeps tests of one name in two files apart. `vector_outer_index` keeps the repeats of a [sweep around several steps](../tests/sweeps.md#sweep-levels) apart, because they aren't retries.

Run it in your project folder, with the Python that TesterKit is installed in:

```bash
python flaky_tests.py
```

```text
2b12af6f-2b31 SN006 ripple
    errored TimeoutError: no reply from the DMM
    passed
e222bd09-eaa3 SN004 ripple
    failed
    passed
```

## List entries

Each entry starts with the run, the serial number of the unit and the step. The attempts follow, with their message.

- **`errored` with a message:** the test broke before the unit was judged. Here the multimeter didn't reply.
- **`errored` without a message:** one value of a sweep errored and a later one passed. `list_vectors_for_run` returns the message.
- **`failed` without a message:** a reading was outside its limit. `testerkit show` with the run ID prints the reading. For SN004, it was 51.2 mV with a limit of 50 mV.
- **`failed` with a message:** an `assert` in the test was false, or the test called `pytest.fail()`. The message can take several lines.

**A unit that passed only on a retry may be marginal.** Measure it again before you ship it.

The list doesn't say which values of a sweep needed the retry. `testerkit show` prints them, such as `at vin=5`.

A step that never passed isn't in the list: that is a [failed unit](failed-units.md). Neither is a unit that passed when you started the whole test again. For those, see [Retest rate](retest-rate.md).

To see how close the readings of a step are to the limit on all units, [explore the measurement](explore-measurements.md). If a retry should repeat only errors and never a failed reading, [set `when`](../tests/retry-a-step.md#retry-settings).

## Related pages

- [Retries](../tests/retries.md): what is repeated, and what is saved.
- [Retest rate](retest-rate.md): units that were tested more than once.
- [Compare two runs](compare-runs.md): find what changed between two runs.
