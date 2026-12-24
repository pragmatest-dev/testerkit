# Find flaky tests

A flaky test gives different results on the same unit when nothing about the unit has changed.

Flaky tests cost you twice. Good units get tested again, and people stop believing a failure when they see one. TesterKit saves every attempt of every run, so you can find these tests from the results you already have.

A unit that fails the same test every time isn't flaky. Treat that as a real failure.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## The two signs

Here are ten runs of six boards. Every test not mentioned passed.

| Run | Unit | What happened | Run result |
|---|---|---|---|
| 1 | PB-0001 | `test_rail` failed, passed on a **retry** | passed |
| 2 | PB-0002 | `test_ripple` errored: the meter didn't reply | errored |
| 3 | PB-0002 | `test_ripple` passed | passed |
| 4 | PB-0003 | `test_ripple` failed, 50.4 mV | failed |
| 5 | PB-0003 | `test_ripple` passed, 49.7 mV | passed |
| 6 | PB-0003 | `test_ripple` failed, 50.2 mV | failed |
| 7 | PB-0004 | `test_rail` failed, passed on a **retry** | passed |
| 8 | PB-0005 | `test_line_regulation` failed at 5.0 V, passed on a **retry** | passed |
| 9 | PB-0006 | `test_load` failed, 2.40 V | failed |
| 10 | PB-0006 | `test_load` failed, 2.41 V | failed |

1. **It passed only after a [retry](../build-tests/retries.md).** Easy to miss, because the run itself passed (runs 1, 7 and 8).
2. **One unit gave different answers in different runs** (PB-0002 and PB-0003).

PB-0006 shows neither sign. It never passed, so that's a real failure.

## Look on screen

1. Open **Metrics**, then **Pareto**, and set **Group by** to **Step**. It counts every attempt, also those a retry made good. The same list in a terminal:

   ```bash
   testerkit metrics pareto --group-by step
   ```

   ```text
   #    Step (step_path)                          Failed   Total    Rate
   ----------------------------------------------------------------------
   1    test_ripple                                    3      10   30.0%
   2    test_rail                                      2      12   16.7%
   3    test_load                                      2      10   20.0%
   4    test_line_regulation                           1      11    9.1%
   ```

2. Look for a **Total** that is higher than your number of runs. There were ten runs and `test_rail` ran 12 times, so it was retried twice.
3. For the other tests, open **UUTs** and look for a unit with numbers in both **Passed** and **Failed**. Then open one of its runs from **Results**. The **UUT History** tab lists the others.

This list can't tell `test_ripple`, which is flaky, from `test_load`, which found a bad board. For that you need the history of each unit, one by one or with the script.

## List them with a script

The script [at the end of this page](#the-script) looks for both signs in your last 200 runs. Run it from your project folder:

```bash
python flaky_tests.py
```

```text
Needed a retry
  test_line_regulation: 1 runs
  test_rail: 2 runs
Different answers on the same unit
  PB-0002 test_ripple: 1 passed, 1 errored
  PB-0003 test_ripple: 1 passed, 2 failed
```

- **Errors point at the bench,** so look at those first. Here the meter didn't reply.
- **`test_rail` needed another try on two different boards,** so the cause is more likely the test than a board.
- **The list names the test, not the conditions.** For `test_line_regulation`, open the run to see that it was 5.0 V that failed.

The script reads the results saved on this bench, not results in TesterKit Cloud.

## Work out why

The readings usually tell you which kind of problem you have. PB-0003 read 50.4, 49.7 and 50.2 mV with a limit of 50 mV.

Is the unit on the edge, or is it the meter? The readings differ by 0.7 mV. Measure the same board ten times without touching it. If the meter alone moves that much, it isn't [good enough for this limit](../fundamentals/how-far-to-trust-a-result.md#is-the-meter-good-enough-for-this-limit). If it repeats much better, the unit is marginal.

| What you see | Likely cause | What to do |
|---|---|---|
| Readings just either side of a limit | A marginal unit, or a meter that can't resolve the limit | Repeat the reading, then check the limit against the spec |
| First reading off, the next one steady | The rail or meter hadn't settled | [Wait until it's ready](../build-tests/write-a-test.md#wait-until-its-ready). A retry only hides it |
| Wild readings with no pattern | Wiring, a loose contact or noise | Check the fixture |
| Errors instead of readings | An instrument that stops replying | Check its connection and timeout |

## Good to know

- **The Retest tab doesn't show flaky tests.** It counts units that ran more than once. A test that recovers inside one run never appears there, and a bad unit that was tested twice does.
- **Give every unit [its own serial number](../fundamentals/what-makes-results-comparable.md#the-same-unit).** The script leaves out runs without one, because nobody knows which board they were.
- **A step that errors can hide others.** In a sequence it stops the run, so the steps after it have no result.
- **One failure isn't a pattern.** Look for the same test across several units before you change it.
- **Same unit, [same conditions](../fundamentals/what-makes-results-comparable.md#the-same-conditions).** If the station, limits or test changed between runs, a different answer may be correct.

## The script

It uses the [Query API](../reference/data/query-api.md), the Python way to read your results.

```python
# flaky_tests.py
from collections import defaultdict

from testerkit.queries import RunsQuery, StepsQuery

retried = defaultdict(set)     # test -> runs in which it needed a retry
results = defaultdict(list)    # (unit, test) -> its result in each run

with RunsQuery() as runs, StepsQuery() as steps:
    for run in runs.list_recent(limit=200):
        if not run.uut_serial_number:    # nobody knows which board this was
            continue
        last = {}
        for step in steps.list_for_run(run.run_id):    # attempts come in order
            last[step.step_path] = step.outcome        # a later attempt replaces an earlier one
            if step.step_retry:
                retried[step.step_path].add(run.run_id)
        for test, outcome in last.items():
            results[run.uut_serial_number, test].append(outcome)

print("Needed a retry")
for test in sorted(retried):
    print(f"  {test}: {len(retried[test])} runs")

print("Different answers on the same unit")
for (unit, test), seen in sorted(results.items()):
    counts = [f"{seen.count(word)} {word}" for word in ("passed", "failed", "errored") if word in seen]
    if "passed" in seen and len(counts) > 1:
        print(f"  {unit} {test}: {', '.join(counts)}")
```

WAITS: issue 14. A command that lists flaky tests would replace the script.
