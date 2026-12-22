# Order, dependencies and stopping

By default every step in a [sequence](sequences.md) runs, even after one has failed. That's usually what you want: one run shows everything that's wrong with the unit.

Sometimes it isn't. There's no point in testing the load response of a board that's shorted, and it may do damage. This page is about deciding what still runs.

## Pick what a failure should stop

| After a step fails, you want to | Use | On |
|---|---|---|
| Run everything else anyway | Nothing. This is the default | |
| Skip only the steps that depend on it | `requires` | The steps that depend on it |
| Stop the whole run | `on_fail: stop` | The step that failed |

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

To stop at the first failure of any step, put `on_fail: stop` at the top of the file. A step can still opt out with its own `on_fail: continue`.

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
- **In a [sweep](sweeps.md), `on_fail: stop` ends at the first failed vector.** The remaining vectors don't run.
- **Cleanup still runs after a stop.** The code after `yield` in a fixture turns the supply off.
