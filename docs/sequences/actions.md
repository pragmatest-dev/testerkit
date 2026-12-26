# Actions

An action is a [step](steps.md) that runs code which does something and isn't meant to judge, such as switching a supply on.

It keeps such code apart from the tests. The step has its own name, time and outcome in the results, and an action that breaks is recorded there with its error.

## Action

The [power board sequence](sequences.md#setup-steps-cleanup) switches the supply on before its tests and off after them:

```yaml
# sequences/power_board.yaml (under setup:)
  - name: power_on
    action: tests/bench.py::power_on
    params: {vin: 12.0}
```

```yaml
# sequences/power_board.yaml (under cleanup:)
  - name: power_off
    action: tests/bench.py::power_off
```

```python
# tests/bench.py (excerpt)
import time


def power_on(psu, vin):
    psu.set_voltage(vin)
    psu.set_current_limit(0.5)
    psu.enable_output()
    time.sleep(0.5)  # wait until the rail has settled


def power_off(psu):
    psu.disable_output()
```

- `action` names the file, then `::` and the function, in the same way as [`test`](steps.md#test-target).
- `psu` is the driver of your power supply, from a [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) in the project's `conftest.py`. An action takes fixtures like a test does.
- `vin`, the voltage, gets its value from the step's `params`.
- The function's name doesn't start with `test`, so a `pytest` run without the sequence doesn't run it as a test.

**On a real bench, `power_on` powers the board.** Set 12 V, 0.5 A and the waiting time to what your board needs.

`power_off` is in `cleanup`, so it also runs after a failure, an error or a stop. [Setup and cleanup](setup-and-cleanup.md) explains the lists.

## Action or test

Use `test` when the code decides whether the unit is good, with a limit or an `assert`. Use `action` for everything else that runs code: switching, waiting, [loading firmware](../tests/program-the-board.md).

An action can still save values, for example with [`measure`](../tests/record-a-value.md), and takes the settings of a test step, such as `params`, `retry` and `timeout_seconds`. The exception is `limits`:

```text
sequences/power_board.yaml: setup.1.limits: an `action:` step takes no `limits:` (it is not meant to judge)
  Fix: use `test:` for a step with limits, or remove `limits:` (the sequence's own `limits:` apply to the action)
```

If the function judges anyway, the verdict counts: a reading outside a limit fails the step and the run. For an action that takes `verify`, TesterKit's function that judges a reading, pytest shows a warning:

```text
ConfigWarning: action 'power_on' takes `verify`, so it judges; the verdict counts. Use `test:` for a step that judges, or remove the judging from the code
```

## Action outcome

An action that reaches its end without judging is `done`. One that breaks, for example because the supply doesn't reply, is `errored`:

```text
Step Results:
   0. connect_uut [setup]: done
      observed connect_uut=True
   1. power_on [setup]: errored
      OSError: no reply
   2. rail_3v3 [steps]: skipped
      step 'rail_3v3' not run: setup step 'power_on' errored
   3. rail_5v [steps]: skipped
      step 'rail_5v' not run: setup step 'power_on' errored
   4. power_off [cleanup]: done
```

pytest itself shows a `done` step as passed and an `errored` one as FAILED, or as ERROR if a fixture broke.

A `done` step doesn't make a run pass or fail. If all steps are `done`, so is the run: nothing was judged.

**Don't rely on `passed` for an action that uses `measure`.** If the sequence has a limit of that name, the step is `passed` even when the value is outside it. Use `verify` in a test to judge.

**A `done` step can leave the output off.** The supply can accept the command and still deliver nothing. To be sure, measure the rail in a test step with a limit.

## Related pages

- [Setup and cleanup](setup-and-cleanup.md): where to switch things on and off.
- [Program the board](../tests/program-the-board.md): an action that loads firmware.
- [Outcomes](../runs/outcomes.md): every outcome.
