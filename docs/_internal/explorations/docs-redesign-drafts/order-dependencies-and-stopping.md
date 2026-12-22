# Order, dependencies and stopping

By default a [sequence](sequences.md) carries on after a step **fails**, and stops after a step **errors**.

A failure is about the unit, and one run should show everything that's wrong with it. An error means the bench or the test is broken, so the readings after it can't be trusted.

Sometimes that isn't what you want. There's no point in testing the load response of a board that's shorted, and it may do damage. This page is about deciding what still runs.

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

If `input_short` fails, nothing else starts. If `output` fails, only `load_response` is left out.

Why does a step need `requires` when `input_short` already stops the run? Because you may run one step on its own. `pytest -k led` then checks for a short first, and doesn't power a shorted board.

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

The required step must have passed, or be [done](outcomes.md). If it was skipped, the step that needs it is skipped too, and so on down the line.

## Stop the run

Use `on_fail: stop` when carrying on is unsafe or a waste of time. The steps that didn't start are still listed:

```text
Step Results:
   0. input_short: failed (1 measurements)
   1. output: never_ran
   2. load_response: never_ran
   3. led: never_ran
```

pytest shows the same steps as `SKIPPED (not started: the run is stopping)`.

To stop at the first failure of any step, put `on_fail: stop` at the top of the file. A step can still opt out with its own `on_fail: continue`.

### Failed or errored?

`on_fail` is for a missed limit or a failed `assert`. `on_error` is for everything else: a meter that didn't answer, a reading that came back empty, a typo in the test. [Outcomes](outcomes.md) explains the difference.

Use `on_error: continue` for a step that can break without spoiling the ones after it, such as reading a room thermometer. It works at the top of the file too.

## End a step that hangs

An instrument that never answers can hold a bench all night. Give the step a time limit in seconds:

```yaml
  - name: load_response
    test: tests/test_board.py::test_load_response
    timeout_seconds: 60
```

A step that runs past it is errored, so the run stops and cleanup runs. The limit covers one attempt at one vector. It doesn't cover connecting to instruments or setting up fixtures.

> **Give a slow cleanup step its own limit.** At the top of the file, `timeout_seconds` applies to every test and action, `cleanup` included. A supply that takes 30 seconds to ramp down is cut off by a limit of 10.

A driver that's stuck in its vendor's code may not stop until that call returns.

## Leave a step out for now

The bench has no electronic load this week. Don't delete the step. Skip it and give the reason:

```yaml
  - name: load_response
    test: tests/test_board.py::test_load_response
    skip: "no electronic load on this bench"
```

The reason is saved with the run, so a missing result explains itself.

## Good to know

- **`requires` can only name an earlier step.** `testerkit validate` reports a name that comes later or doesn't exist.
- **A skipped step doesn't fail the run.** The run can still say passed, so look for skipped steps before you release a unit.
- **[Retries](retries.md) come first.** `on_fail` and `requires` look at the last attempt.
- **In a [sweep](sweeps.md), `on_fail: stop` ends at the first failed vector.** A vector that errors ends it too, unless the step says `on_error: continue`.
- **Cleanup still runs after a stop:** every step under [`cleanup`](sequences.md#turn-things-on-and-off), and the code after `yield` in a fixture.
