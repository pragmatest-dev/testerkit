# Outcomes

Every run ends with an outcome, and so does every step, vector and reading in it. It tells you what to do next: ship the unit, repair it, or fix the bench and test again.

A run is made of **steps**, usually one per test. A test that runs at several conditions has a **vector** for each one.

pytest only knows passed and failed. A meter that didn't answer and a rail that's out of limits look the same to it. TesterKit keeps them apart, because one is a problem with your bench and the other is a problem with the unit.

## What each one means

| Outcome | What happened | What to do |
|---|---|---|
| **passed** | Something was judged, and all of it was good | Check that no step was skipped or never ran, then ship it |
| **failed** | Something was judged, and it was bad | Repair the unit |
| **errored** | The test broke before it could judge | Fix the bench or the test, then test again |
| **done** | It ran, but nothing was judged | Check that this was the plan. It's normal for an [action](sequences.md#turn-things-on-and-off) |
| **skipped** | It was left out: on purpose, or because a step it needs didn't pass | Check the reason |
| **terminated** | Someone stopped the run, and cleanup was tried | Check the cleanup steps, look for a failed step, then test again |
| **aborted** | The program was killed before cleanup finished | Check the bench is safe first |

Errored doesn't mean the unit is bad. It means the run can't tell you. An errored or terminated run can still have a failed step in it, so look at the steps before you test again.

## What causes each one

```python
# tests/test_outcomes.py
def test_passed(verify):
    verify("v_rail", 3.31, limit={"low": 3.2, "high": 3.4, "unit": "V"})


def test_failed(verify):
    verify("v_rail", 3.05, limit={"low": 3.2, "high": 3.4, "unit": "V"})


def test_errored():
    raise TimeoutError("no reply from the DMM")


def test_done(measure):
    measure("i_in", 0.42, unit="A")
```

`testerkit show` lists the outcome of each step:

```text
Step Results:
   0. test_passed: passed (1 measurements)
   1. test_failed: failed (1 measurements)
   2. test_errored: errored
   3. test_done: done (1 measurements)
```

The two that surprise people are errored and done:

| In the test | Outcome |
|---|---|
| `verify` inside its limits, or an `assert` that holds | passed |
| `verify` outside its limits, or an `assert` that doesn't hold | failed |
| Any other error: a timeout, a typo, a fixture that can't connect | errored |
| `verify` with an empty reading (`None`) | errored |
| `verify` with no limit anywhere | errored |
| `measure` without limits, or no check at all | done |

A test that checks nothing can't pass. If you expected passed and got done, a `verify` is missing.

## How a run gets its outcome

A run takes the worst outcome of its steps, and a step takes the worst of its readings. From worst to best:

**aborted, terminated, errored, failed, passed, done, skipped**

So the run above is **errored**, although one of its steps failed. One done or skipped step doesn't stop a run from passing.

Cleanup counts too. If the code after `yield` in a fixture breaks, the run is errored, even though the test itself still says passed.

With [retries](retries.md), only the last attempt counts. The earlier ones keep their own outcomes.

## Steps that never ran

A run can [stop early](order-dependencies-and-stopping.md): a step in a sequence errored, a step with `on_fail: stop` failed, or someone pressed Ctrl-C. The steps that hadn't started are still listed, so you can see what wasn't tested:

```text
Step Results:
   0. power: failed (1 measurements)
   1. ripple: never_ran
```

## Good to know

- **pytest's word can differ.** It usually reports a failed step and an errored one both as `FAILED`. Look at the saved run to tell them apart.
- **Don't judge a unit by pytest's exit code alone.** If a driver returns `None` where a reading should be, the step is saved as errored but pytest prints `PASSED`. A sequence then stops and pytest reports a problem. Without a sequence, pytest carries on and exits as if all was well.
- **An aborted run can take up to a minute to appear.** Until then it's listed as `RUNNING`.
- **A failed `verify` ends the test there,** unless the test [loops over its own vectors](sweeps.md#good-to-know) and the step doesn't say `on_fail: stop`. The lines after it don't run, so later readings in that test are missing. Put checks that don't depend on each other in separate tests.
- **`pytest.fail()` counts as errored.** Use `verify` or `assert` when the unit is at fault.
