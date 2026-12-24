# Outcomes

Every run ends with an outcome, and so does every step, vector and reading in it. It tells you what to do next: pass the unit on, repair it, or fix the bench and test again.

A run is made of **steps**, usually one per test. A test that runs at several conditions has a **vector** for each one.

pytest only knows passed and failed. A meter that didn't answer and a rail that's out of limits look the same to it. TesterKit keeps them apart, because one is a problem with your bench and the other is a problem with the unit.

> **Draft note, remove before publishing.** Checked on main `4cdfcd39`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Two questions decide it

```text
Did it run to the end?
├─ No, it was left out ........................ skipped
├─ No, something broke ........................ errored
├─ No, a person stopped it .................... terminated
├─ No, the program was killed ................. aborted
└─ Yes, or it stopped at a bad reading.
   Was anything judged?
   ├─ Yes, and all of it was good ............. passed
   ├─ Yes, and something was bad .............. failed
   └─ No ...................................... done
```

| Outcome | What to do |
|---|---|
| **passed** | Check that no step was skipped or never ran. The unit passed this sequence, for [what it tests](how-far-to-trust-a-result.md#a-pass-covers-only-what-was-tested). It's ready to ship when it has passed [every sequence it needs](what-makes-results-comparable.md#one-passed-sequence-isnt-a-passed-unit) |
| **failed** | [Look at the reading](../run-and-operate/when-a-unit-fails.md), then repair the unit |
| **errored** | Fix the bench or the test, then test again. The unit may be fine |
| **done** | Check that this was the plan. It's normal for an [action](../build-tests/sequences.md#turn-things-on-and-off) |
| **skipped** | Check the reason |
| **terminated** | Check the cleanup steps, look for a failed step, then test again |
| **aborted** | Check that the bench is safe before you touch it. Cleanup didn't finish |

## See each one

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
      TimeoutError: no reply from the DMM
   3. test_done: done (1 measurements)
```

**Only two things are a verdict on the unit: a `verify`, and an `assert`.** Everything else follows from that:

| In the test | Outcome |
|---|---|
| `verify` inside its limits, or an `assert` that holds | passed |
| `verify` outside its limits, or an `assert` that doesn't hold | failed |
| Any other error: a timeout, a typo, a fixture that can't connect | errored |
| `pytest.fail("…")`, in spite of its name | errored |
| `verify` with an empty reading (`None`) | errored |
| `verify` with no limit anywhere | done in `development`, with a warning. errored in any other [phase](phases.md) |
| [`measure`](../build-tests/record-a-value.md#how-verify-and-measure-differ), or no check at all | done |

An `assert` that holds counts only in your own test files and `conftest.py`, not in a helper module or an [installed package](https://docs.pytest.org/en/stable/how-to/writing_plugins.html#assertion-rewriting). One that doesn't hold fails the step wherever it is.

A reading exactly on the limit passes. If you expected passed and got done, a `verify` is missing.

> **Don't give `measure` a limit.** `measure` never judges, even if you give it one. The reading says done, but today the step then says **passed**, whatever the value was. Use `verify` when the limit matters.

## When pytest and TesterKit disagree

If a driver returns `None` where a reading should be, pytest and the saved run tell you different things about the same test:

| pytest prints | `testerkit show` says |
|---|---|
| `tests/test_rail.py::test_rail PASSED` | `test_rail: errored` |
| `1 passed`, exit code 0 | `Outcome: errored` |

pytest only reports a test that stopped. An empty reading doesn't stop it. **Trust the saved run,** and don't let a script ship a unit on pytest's exit code. In a [sequence](../build-tests/sequences.md) the run stops after such a step and the exit code is 1, although pytest still prints `PASSED` beside it.

The other way round, pytest prints `FAILED` for a failed step and an errored one alike. The saved run tells you which.

## How a run gets its outcome

A step takes the worst outcome of what's in it, and a run takes the worst of its steps. From worst to best:

**aborted, terminated, errored, failed, passed, done, skipped**

The order answers one question: how much can you still trust this record?

- **Errored is worse than failed** because some checks gave no answer, so the record is incomplete. It doesn't cancel the failure. The failed step is still in the list, so a board that missed a limit still goes to repair.
- **Terminated and aborted are worse still.** Someone or something ended the run, and that must not be hidden by whatever broke on the way out.
- **Passed ranks above done and skipped,** so one step that judged nothing doesn't stop a run from passing.

The four tests above make a run that is **errored**. Without `test_errored` it would be failed, and without `test_failed` as well it would be passed.

Cleanup counts too. If the code after `yield` in a fixture breaks, the step and the run are errored, although pytest prints `PASSED` first. The unit was good, and the supply may still be on.

With [retries](../build-tests/retries.md), only the last attempt counts. The earlier ones keep their own outcomes.

## What an errored run does to yield

An errored run in which nothing failed is left out of yield, because it says nothing about the unit. Fix the bench and test the unit again. See [Yield and metrics](../analyze-results/yield-and-metrics.md#first-pass-and-final-yield).

## Steps that never ran

A run can [stop early](../build-tests/order-dependencies-and-stopping.md): a step in a sequence errored, a step with `on_fail: stop` failed, or someone pressed Ctrl-C. The steps that hadn't started are still listed, so you can see what wasn't tested:

```text
Step Results:
   0. power: failed (1 measurements)
   1. ripple: never_ran
      not started: run stopped after `power` failed (on_fail: stop)
```

`never_ran` isn't an outcome, because nothing happened to judge. It doesn't change the outcome of the run either. That's why you check the list before you ship.

## Good to know

- **A failed `verify` ends the test there.** The lines after it don't run, so later readings in that test are missing. [Record first, judge last](../build-tests/record-a-value.md#record-first-judge-last). The exception is a test that [loops over its own vectors](../build-tests/sweeps.md#loop-inside-the-test).
- **A test marked `xfail` is saved as passed** when it fails, because you said you expected it. Don't use it on a unit.
- **An aborted run says `RUNNING` at first,** usually for less than a minute, and for 15 minutes or more after a power cut. See [Where your data goes](where-your-data-goes.md#when-something-goes-wrong).

WAITS: metrics rules (Y229). "What an errored run does to yield" describes them, as Yield and metrics does. Today an errored run counts against yield, as if the unit had failed.

WAITS: issue 1. When it's in, a `measure` with a limit leaves the step done, and the warning about it goes.
