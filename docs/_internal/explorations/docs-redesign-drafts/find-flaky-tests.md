# Find flaky tests

A flaky test gives different results on the same unit when nothing about the unit has changed.

Flaky tests cost you twice. Good units get tested again, and people stop believing a failure when they see one. TesterKit saves every attempt of every run, so you can find these tests from the results you already have.

A unit that fails the same test every time isn't flaky. Treat that as a real failure.

## List your flaky tests

Two signs give a flaky test away. It passed only after a [retry](../execution/retries.md), or the same unit passed it in one run and failed it in another. The first kind is easy to miss, because the run itself passed.

This script looks for both in your last 200 runs, using the [Query API](../../reference/data/query-api.md):

```python
# flaky_tests.py
from collections import defaultdict

from testerkit.queries import RunsQuery, StepsQuery

retried = defaultdict(set)     # test -> runs that needed a retry
outcomes = defaultdict(list)   # (unit, test) -> final outcome in each run

with RunsQuery() as runs, StepsQuery() as steps:
    for run in runs.list_recent(limit=200):
        final = {}
        for step in steps.list_for_run(run.run_id):   # attempts come in order
            final[step.step_path] = step.outcome
            if step.step_retry:
                retried[step.step_path].add(run.run_id)
        if run.uut_serial_number:
            for test, outcome in final.items():
                outcomes[run.uut_serial_number, test].append(outcome)

print("Needed a retry")
for test, run_ids in sorted(retried.items(), key=lambda item: -len(item[1])):
    print(f"  {test}: {len(run_ids)} runs")

print("Passed and failed on the same unit")
for (unit, test), seen in outcomes.items():
    passed = seen.count("passed")
    failed = seen.count("failed") + seen.count("errored")
    if passed and failed:
        print(f"  {unit} {test}: {passed} passed, {failed} failed")
```

Run it from your project folder with `python flaky_tests.py`:

```text
Needed a retry
  test_rail: 2 runs
  test_line_regulation: 1 runs
Passed and failed on the same unit
  PB-0003 test_ripple: 1 passed, 2 failed
```

- **`test_rail`** is the one to start with. It needed another try in 2 of the 9 runs in this example.
- **`test_ripple`** gave `PB-0003` two different answers, so it's worth a look.
- **`PB-0006`** isn't listed, though it failed `test_load` twice. It never passed, so that's a real failure.

The script reads the results saved on this bench, not results in TesterKit Cloud.

## Work out why

The readings usually tell you which kind of problem you have. Open that unit's runs from the [results page](../../reference/operator-ui/results/list.md) and compare them. For `PB-0003`, the limit is 50 mV or less:

| Run | `ripple` | Outcome |
|---|---|---|
| First | 50.4 mV | failed |
| Second | 49.7 mV | passed |
| Third | 50.2 mV | failed |

These readings sit on either side of the limit, so the unit is marginal. The test is doing its job.

| What you see | Likely cause | What to do |
|---|---|---|
| Readings just either side of a limit | A marginal unit, or a limit that's too tight | Check the limit against the spec |
| First reading off, the next one steady | The rail or meter hadn't settled | Wait for it to settle, or keep the retry |
| Wild readings with no pattern | Wiring, a loose contact or noise | Check the fixture |
| Errors instead of readings | An instrument that stops replying | Check its connection and timeout |

## Good to know

- **The Retest tab doesn't show retries.** On the [Metrics page](../../reference/operator-ui/metrics.md#retest) it counts units that ran more than once. A test that recovers inside one run never appears there, and a bad unit that was tested twice does.
- **Give every unit its own serial number.** Runs started without `--uut-serial` are all saved as `UUT001`, so different boards look like one unit that keeps changing its answer.
- **Commit the script.** A file git doesn't know about counts as an uncommitted change, and your next production run is saved as `development`.
- **A step that errors can hide others.** It stops the sequence, so the steps after it have no result in that run.
- **One failure isn't a pattern.** Look for the same test across several units before you change it.
- **Same unit, same conditions.** If the station, limits or test changed between runs, a different answer may be correct.
