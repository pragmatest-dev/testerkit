# Dependencies

A dependency says that a [step](steps.md) runs only if an earlier step of the same sequence succeeded. For example, a burn-in that needs a good 3.3 V rail states `requires: [rail]`.

By default, a sequence goes on after a step fails. Without the dependency, the burn-in would run on a board whose rail is out of its limits.

## Requirement

In this sequence, `burn_in` requires `rail`, and `rail_warm` requires `burn_in`:

```yaml
# sequences/warm_board.yaml
setup:
  - name: power_on
    action: tests/bench.py::power_on
    params: {vin: 12.0}

steps:
  - name: rail
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
  - name: input_current
    test: tests/test_power_board.py::test_input_current
    limits:
      i_in: {low: 0.03, high: 0.06, unit: A}
  - name: burn_in
    action: tests/bench.py::burn_in
    params: {seconds: 2}
    requires: [rail]
  - name: rail_warm
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    requires: [burn_in]
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

- `test_rail` and `test_input_current` are tests in the project. Each takes one reading and judges it.
- `power_on`, `burn_in` and `power_off` are functions in `tests/bench.py`; [Control the flow](control-the-flow.md) shows the files. `burn_in` waits with the supply on, while the board is in an oven. Its two seconds only keep the example short. **On a real bench, `power_on` powers the board** at `vin`, in volts.
- `requires` is a list of step names. Each step in it has to end as `passed` or `done`, the [outcome](../runs/outcomes.md) of a step that ran without judging anything.

`input_current` states no requirement, so a failed `rail` doesn't keep it from running.

`requires` can name a setup step such as `power_on`, but doesn't need to. If one fails or errors, all of `steps` is skipped anyway.

## Unmet requirement

If a required step ended in any other way, the step is skipped, and the reason is saved. In this run, a stand-in for the multimeter read 3.05 V at `rail`:

```text
Step Results:
   0. power_on [setup]: done
   1. rail [steps]: failed (1 measurements)
   2. input_current [steps]: passed (1 measurements)
   3. burn_in [steps]: skipped
      step 'burn_in' requires 'rail', which failed
   4. rail_warm [steps]: skipped
      step 'rail_warm' requires 'burn_in', which was skipped
   5. power_off [cleanup]: done
```

`rail_warm` is skipped too, because a skipped step doesn't meet a requirement.

An error is different: by default, it stops the run. If `rail` errors, `burn_in` is never reached, so its requirement isn't checked. With [`on_error: continue`](failures-and-errors.md) on `rail`, the run goes on and `burn_in` is skipped.

What a required step has to do, in special cases:

- **With a [retry](../tests/retries.md),** its last attempt has to succeed.
- **With a [sweep](../tests/sweeps.md),** a test repeated under several conditions, one failed vector is enough to leave the requirement unmet.
- **When it calls [another sequence](called-sequences.md),** the result of the whole call is what matters. You can't name a step inside the call.

Only this run matters. If `rail` passed in an earlier run, that doesn't meet the requirement.

## Partial runs

When you run one step, the steps it requires run too, and so do `setup` and `cleanup`. [Step selection](step-selection.md#required-steps) has an example.

## Order rule

`requires` doesn't change the order. Steps run from top to bottom, so a required step has to be above the step that requires it. Otherwise the run doesn't start. `testerkit validate` reports the same (paths here are shortened):

```text
sequences/warm_board.yaml: steps.rail.requires: step 'rail' requires 'input_current', which comes later in the sequence
  Fix: move 'input_current' above 'rail', or remove the requirement
```

A name that isn't a step of the sequence is an error too:

```text
sequences/warm_board.yaml: steps.rail.requires: step 'rail' requires 'power_onn', which is not a step
  Fix: name one of the sequence's steps: power_on, rail, input_current, burn_in, rail_warm, power_off
```

A step in `cleanup` can't have `requires`, because every cleanup step runs, whatever happened before it.

## Related pages

- [Skips](skips.md): leave a step out yourself.
- [Failures and errors](failures-and-errors.md): whether the run goes on.
- [Control the flow](control-the-flow.md): add a requirement to a sequence, step by step.
- [Step selection](step-selection.md): run part of a sequence.
