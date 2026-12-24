# Order, dependencies and stopping

By default a [sequence](sequences.md) carries on after a step **fails**, and stops after a step **errors**. Plain pytest, without a sequence, carries on after both.

A failure is about the unit, and one run should show everything that's wrong with it. An error means the bench or the test is broken, so the readings after it can't be trusted.

Sometimes that isn't what you want. There's no point in testing the load response of a board that's shorted, and it may do damage. This page is about deciding what still runs.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Pick what should stop

| You want to | Use | On |
|---|---|---|
| Skip only the steps that depend on a failed one | `requires` | The steps that depend on it |
| Stop the run when a step fails | `on_fail: stop` | The step that can fail |
| Carry on when a step errors | `on_error: continue` | The step that can error |

```yaml
# sequences/board_check.yaml
steps:
  - name: input_short
    test: tests/test_board.py::test_input_short
    on_fail: stop

  - name: output
    test: tests/test_board.py::test_output
    requires: [input_short]

  - name: load_response
    test: tests/test_board.py::test_load_response
    requires: [output]

  - name: led
    test: tests/test_board.py::test_led
    requires: [input_short]
```

Here is what each problem does to the four steps:

| What goes wrong | `input_short` | `output` | `load_response` | `led` |
|---|---|---|---|---|
| `input_short` **fails** | failed | not started | not started | not started |
| `output` **fails** | passed | failed | skipped | passed |
| `output` **errors** | passed | errored | not started | not started |
| `led` **fails** | passed | passed | passed | failed |

Rows two and three are the ones to compare. The same step goes wrong, but a low reading is news about the unit and the run goes on. A meter that doesn't answer stops the run, even though nobody wrote `on_error`.

Why does a step need `requires` when `input_short` already stops the run? Because in `development` you may run one step on its own. `pytest -k led` then checks for a short first, and doesn't power a shorted board.

## Skip what can't work

A step that depends on a failed one can only fail too, and then you have two failures to look into and one cause. With `requires`, the second one is skipped, and `pytest -v -rs` says why. Here the output is low:

```text
sequences/board_check.yaml::input_short PASSED
sequences/board_check.yaml::output FAILED
sequences/board_check.yaml::load_response SKIPPED
sequences/board_check.yaml::led PASSED
SKIPPED [1] … step 'load_response' requires 'output', which failed
1 failed, 2 passed, 1 skipped
```

`led` still ran, because it doesn't depend on the output.

The required step must have passed, or be [done](../fundamentals/outcomes.md), in this run. A pass from an earlier run doesn't count, because the unit may have changed since. If the required step was skipped, the step that needs it is skipped too, and so on down the line: a check that didn't run hasn't proved anything.

## Stop the run

Use `on_fail: stop` when carrying on is unsafe or a waste of time. The steps that didn't start are still listed:

```text
Step Results:
   0. input_short: failed (1 measurements)
   1. output: never_ran
      not started: run stopped after `input_short` failed (on_fail: stop)
   2. load_response: never_ran
      not started: run stopped after `input_short` failed (on_fail: stop)
   3. led: never_ran
      not started: run stopped after `input_short` failed (on_fail: stop)
```

`never_ran` means the run ended before the step's turn came. pytest prints the same steps as `SKIPPED (not started: the run is stopping)`. A step that is **skipped** in the results had its turn, and there was a reason to leave it out.

**In a [called sequence](reuse-a-sequence.md#a-stop-ends-the-call-not-the-run), `on_fail: stop` ends that call and not the run.** The next step of the calling sequence still starts. If that step powers the board, write `on_fail: stop` on the call as well.

To stop at the first failure of any step, put `on_fail: stop` at the top of the file. A step can still opt out with its own `on_fail: continue`.

### Failed or errored?

`on_fail` is for a missed limit or a failed `assert`. `on_error` is for everything else: a meter that didn't answer, a reading that came back empty, a typo in the test. [Outcomes](../fundamentals/outcomes.md#two-questions-decide-it) explains the difference.

Use `on_error: continue` for a step that can break without spoiling the ones after it, such as reading a room thermometer. The later steps run, except those that `requires` this one. The run is still saved as errored, because one of its answers is missing. With it on `output`, the third row of the table becomes:

```text
Step Results:
   0. input_short: passed (1 measurements)
   1. output: errored
      TimeoutError: no reply from the DMM
   2. load_response: skipped
      step 'load_response' requires 'output', which errored
   3. led: passed (1 measurements)
```

It works at the top of the file too.

## End a step that hangs

An instrument that never answers can hold a bench all night. Give the step a time limit in seconds:

```yaml
  - name: load_response
    test: tests/test_board.py::test_load_response
    timeout_seconds: 60
```

A step that runs past it is errored, so the run stops and cleanup runs:

```text
E   testerkit.execution.step_timeout.StepTimeout: step 'load_response' ran past its limit of 60 s (`timeout_seconds`)
```

**There's no limit unless you set one.** TesterKit can't know whether twenty minutes is a hang or a soak.

**The limit is for one attempt at one vector.** With 60 seconds, three vectors and one [retry](retries.md), the step can take up to six minutes, plus any retry delay.

**Only the test's own time counts.** The clock doesn't run while the step sets up its fixtures, waits for an instrument another board is using, or waits for an operator to answer. None of those means that the test hangs.

> **Give a slow cleanup step its own limit.** At the top of the file, `timeout_seconds` applies to every test and action, `cleanup` included. A supply that takes 30 seconds to ramp down is cut off by a limit of 10.

> **Set a timeout in the driver too.** TesterKit can only interrupt Python. If the driver is stuck inside its vendor's library, the step doesn't end until that call returns. On Windows, the same is true of any read that blocks.

## Leave a step out for now

The bench has no electronic load this week. Don't delete the step. Skip it and give the reason:

```yaml
  - name: load_response
    test: tests/test_board.py::test_load_response
    skip: "no electronic load on this bench"
```

The reason is saved with the run, so a missing result explains itself.

## Good to know

- **`requires` can only name an earlier step.** Steps run from top to bottom, so a later one has no result yet. `testerkit validate` reports a name that comes later or doesn't exist.
- **Readings after a stop come only from the better units.** The bad ones never got that far, so the later steps look better than they are.
- **A skipped step doesn't fail the run.** The run can still say passed, though [a pass covers only what was tested](../fundamentals/how-far-to-trust-a-result.md#a-pass-covers-only-what-was-tested). Look for skipped steps before you release a unit. In a [phase that counts](../fundamentals/phases.md#the-rules-you-can-change), a run with steps left out by `-k` or a path doesn't start. A `skip:` in a file is allowed.
- **[Retries](retries.md) come first.** `on_fail` and `requires` look at the last attempt.
- **In a [sweep](sweeps.md), `on_fail: stop` ends at the first failed vector.** A vector that errors ends it too, unless the step says `on_error: continue`.
- **Cleanup still runs after a stop:** every step under [`cleanup`](sequences.md#turn-things-on-and-off), and the code after `yield` in a fixture.
