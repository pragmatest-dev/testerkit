# Outcomes

An outcome is the word TesterKit saves for how a test ended: `failed` when a reading was outside its limit, `errored` when the multimeter didn't answer. Each test is a [step](../sequences/steps.md). Every step that ran or was skipped has an outcome, and so have every [reading](../tests/measurements.md) and the whole [run](runs.md), the results of testing one unit once.

`failed` and `errored` are separate because a failed reading is a result, and the next readings are still worth taking. After an error, the state of the bench is unknown.

You need this page only when a run ends as something other than `passed`.

This run was stopped with Ctrl-C during its burn-in test. Some lines are left out:

```text
$ testerkit show 984d760a-bf79
Test Run: 984d760a-bf79-46ab-ae69-3143087907c2
  UUT Serial: SN001
  Outcome: terminated

Step Results:
   0. test_output_voltage: passed (1 measurements)
   1. test_idle_current: failed (1 measurements)
   2. test_input_voltage: done (1 measurements)
   3. test_full_load: skipped
      no load fitted
   4. test_ripple: errored
      TimeoutError: multimeter didn't answer
   5. test_burn_in: terminated
      KeyboardInterrupt
   6. test_final_voltage: not_started
      stopped with Ctrl-C

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
  i_idle: 0.042 A [failed]  limit 0 to 0.02
  v_in: 5 V [done]
```

The tests check a 3.3 V supply board, the unit under test (UUT), with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. They run without a [sequence](../sequences/sequences.md), a file that lists the steps in order, so `test_burn_in` still starts after the error in `test_ripple`.

## Judged outcomes

These outcomes come from a limit, a Python `assert` or `pytest.fail()`.

| Outcome | Meaning | Example | Effect on the run |
|---|---|---|---|
| `passed` | A `verify` compared a reading with its limit or an `assert` ran, and no check was missed | 3.31 V, limit 3.2 to 3.4 V | `passed`, unless another step ended worse |
| `failed` | A check your test wrote does not hold: a reading missed its limit, an `assert` was false, an expected error didn't come, or your test called [`pytest.fail()`](https://docs.pytest.org/en/stable/reference/reference.html#pytest-fail) | 0.042 A, limit 0 to 0.02 A | `failed` or worse; the next step starts by default, except after a failed [setup step](../sequences/setup-and-cleanup.md) |

**`measure` doesn't check its limit, `verify` does.** Both are [pytest fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) from TesterKit, functions that prepare something a test needs: `measure` only records the reading. The reading is `done`, also when it is outside a limit you gave, and so is a step in which nothing else judged.

**A failure you told pytest to expect with its [`xfail` marker](https://docs.pytest.org/en/stable/how-to/skipping.html#xfail-mark-test-functions-as-expected-to-fail) is `passed`.** The reading stays `failed`.

**A check that does not hold is `failed`, whichever tool checks it:** `assert`, `verify`, a `self.assert...` method, [`pytest.raises` or `pytest.warns`](https://docs.pytest.org/en/stable/how-to/assert.html#assertions-about-expected-exceptions) that gets nothing or the wrong warning, or a test marked `@unittest.expectedFailure` that passes. `errored` is for an exception nobody asked for, a time-out, or a test that is used wrong.

**A [`unittest.TestCase`](https://docs.python.org/3/library/unittest.html) test is saved like this, in a sequence step too.** A false `self.assertEqual` is `failed`, another error is `errored`, `skipTest` is `skipped`, and a failure marked `@unittest.expectedFailure` is `passed`. A true `self.assertEqual` is not counted as judging: the test is `done`, not `passed`, unless something else in it judged.

**An `assert` also counts in a helper file of your tests folder,** such as a function that checks a status LED for several tests: the test is `passed`, as with the `assert` in the test itself. The tests folder is what pytest's [`testpaths`](https://docs.pytest.org/en/stable/reference/reference.html#confval-testpaths) names; without it, your project's `tests/` folder; without that, the folder you gave `pytest`. Outside it, an `assert` counts in a test file, in a `conftest.py` and in a module you name with [`pytest.register_assert_rewrite`](https://docs.pytest.org/en/stable/how-to/assert.html#assertion-rewriting). One below a folder named `drivers` never does: it checks the driver, not the unit.

## Unjudged outcomes

| Outcome | Meaning | Example | Effect on the run |
|---|---|---|---|
| `done` | The step finished, but nothing was judged: no `verify` with a limit and no `assert` ran | The input voltage is recorded without a limit | `done`, if no step was judged or ended worse |
| `skipped` | The step was left out on purpose | No load is fitted | None; if every step of a run was skipped, the run is `skipped` |
| `errored` | An error other than a missed check | The multimeter's driver raises a timeout | `errored` or worse; by default a sequence [goes straight to its cleanup steps](../sequences/failures-and-errors.md); without a sequence, the remaining tests run |

A reading of `None` given to `verify` is also `errored`, and so is a test whose [fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html) breaks, with `pytest.fail()` too. If a test's cleanup raises an error, a `passed` or `done` step becomes `errored`; a `failed` one stays `failed`, and the run is `errored`. When pytest's `skip` marker is on every test, [there is no run](runs.md#run-start).

## Early endings

These outcomes say whether cleanup, such as switching the supply off after a test, was attempted.

| Outcome | Meaning | Example | Effect on the run |
|---|---|---|---|
| `terminated` | You stopped the run, or TesterKit did because a prompt went unanswered or an instrument couldn't be connected during a test; cleanup was attempted | You press Ctrl-C | `terminated` |
| `aborted` | The run ended without its full cleanup | The process is killed | `aborted` |

A run whose process is killed keeps its steps and every `failed` or `errored` reading. A `passed` or `done` reading is saved in a group with others, so the ones from about the last second can be missing.

After `aborted`, [check the bench](stop-a-run.md): an output can still be on. After `terminated`, check the outcomes of the cleanup steps.

## Run outcome

A run gets the most severe outcome of its steps, or of what ended it early. Most severe first:

`aborted`, `terminated`, `errored`, `failed`, `passed`, `done`, `skipped`

- **A retried step counts once,** with its last attempt. [Every attempt is saved](../tests/retries.md).
- **A step [repeated under several conditions](../tests/sweeps.md)** gets the most severe outcome among them.
- **A run can end worse than all its steps.** If pytest itself crashes after two passed steps, the run is `errored`.
- **An instrument that [can't be connected during a test](run-lifecycle.md#connection), or whose calibration the phase refuses there,** makes that step `errored` and the run `terminated`.

## Not started

A step that didn't start before the run ended has no outcome. `testerkit show` prints `not_started` and the run's page shows "Not Started". The run can still be `passed`.

While the run is going, a step still to come has no status on the run's page. `testerkit show` and reports already say `not_started`.

The same goes for tests left out with pytest's `-k` option, which selects by name. In a sequence, steps left out that way are `skipped`.

## Related pages

- [Step records](../data/step-records.md): what is saved for each step.
- [Metrics](../analysis/metrics.md): how outcomes become yield.
