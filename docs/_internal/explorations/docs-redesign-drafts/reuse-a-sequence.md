# Reuse a sequence

Two rails need the same check with different numbers. A step can run a whole sequence, so you write the check once and call it for each rail.

If the copies drift apart, a fix reaches one rail and not the other. But don't start here. For a single test at two settings, two steps are enough, and there's one file less to open.

## First, try two steps

```python
# tests/test_output.py
def test_output(powered, psu, dmm, verify, channel, vin=5.0):
    psu.set_voltage(vin)
    verify("v_out", dmm.measure_dc_voltage(channel))
```

```yaml
# sequences/two_rails.yaml
steps:
  - name: rail_3v3
    test: tests/test_output.py::test_output
    params: {channel: "1"}
    limits:
      v_out: {low: 3.2, high: 3.4, unit: V}

  - name: rail_1v8
    test: tests/test_output.py::test_output
    params: {channel: "2"}
    limits:
      v_out: {low: 1.75, high: 1.85, unit: V}
```

When each rail needs several steps, move them to a sequence of their own.

## Write a sequence that takes settings

```yaml
# sequences/rail.yaml
description: One output, at one input voltage
params:
  channel: "1"
  vin: 5.0
  v_low: 3.2
  v_high: 3.4

steps:
  - name: output
    test: tests/test_output.py::test_output
    params: {channel: {param: channel}, vin: {param: vin}}
    limits:
      v_out: {low: {param: v_low}, high: {param: v_high}, unit: V}
```

**`params` means two things here.** At the top of the file it lists the settings a caller may change, with the value each has if nobody does. In a step it gives values to the test, or to the sequence the step calls. `{param: channel}` joins the two: "use the sequence's `channel` here".

## Call it

```yaml
# sequences/board_check.yaml
steps:
  - name: rail_3v3
    sequence: rail

  - name: rail_1v8
    sequence: rail
    params: {channel: "2", v_low: 1.75, v_high: 1.85}
```

On a board with a bad 3.3 V rail:

```text
sequences/board_check.yaml::rail_3v3/output FAILED                       [ 50%]
sequences/board_check.yaml::rail_1v8/output PASSED                       [100%]
1 failed, 1 passed
```

```text
Measurements:
  v_out: 3.05 V [failed]  limit 3.2 to 3.4  at vin=5, channel=1
  v_out: 1.79 V [passed]  limit 1.75 to 1.85  at vin=5, channel=2
```

The step's full name is the call and the step: `rail_1v8/output`. Use it to run that step alone, or to change it in a [profile](profiles.md):

```bash
pytest -v sequences/board_check.yaml::rail_1v8/output
```

A call can also have a [sweep](sweeps.md). The called sequence then runs once for each value:

```yaml
  - name: rail_3v3
    sequence: rail
    sweeps:
      - {vin: [4.5, 5.5]}
```

## A setting doesn't pass through by its name

This looks as if it runs the rail at 4.5 V:

```yaml
# sequences/low_line.yaml, wrong
params:
  vin: 4.5

steps:
  - name: rail_3v3
    sequence: rail
```

It runs at 5.0 V:

```text
  v_out: 3.31 V [passed]  limit 3.2 to 3.4  at vin=5, channel=1
```

`rail` has a `vin` too, but the same name in two files can mean two things: the board's input in one, a regulator's input in the other. So nothing crosses unless the call says it:

```yaml
  - name: rail_3v3
    sequence: rail
    params: {vin: {param: vin}}
```

The wrong version gives one hint, a warning during the run: `param \`vin\` is declared but no step uses it`. `testerkit validate` says OK.

## What a caller can change

Only what the called sequence lists under `params`, and which [instrument](../set-up-the-bench/stations.md) plays a role, with `roles: {dmm: dmm_aux}`. The people who own the sequence can then change its steps without breaking callers they don't know about.

Everything else is refused before anything runs:

```text
steps.rail_1v8.params.chanel: step 'rail_1v8' passes `chanel`, which `rail` does not declare
  Fix: use one of its params: channel, v_high, v_low, vin

steps.0.limits: a call step cannot set `limits:`; the called sequence sets its own
  Fix: set `limits:` in the called sequence, or pass a value through its `params:`
```

`testerkit sequence list` shows what each one takes:

```text
rail(channel=1, vin=5.0, v_low=3.2, v_high=3.4)
```

## A stop ends the call, not the run

`safe_to_power` checks for a shorted input, with `on_fail: stop` on that step. Another sequence calls it before it measures the output:

```yaml
# sequences/power_up.yaml
steps:
  - name: safe
    sequence: safe_to_power

  - name: output
    test: tests/test_board.py::test_output
```

On a shorted board, the rest of `safe_to_power` is left out. Then `output` runs all the same:

```text
Step Results:
   0. safe: failed
   1. input_short: failed (1 measurements)
   2. leakage: never_ran
   3. output: passed (1 measurements)
```

Each sequence decides for itself, so a called one can't end a caller it knows nothing about. **Say in the caller what a failed call means:** `on_fail: stop` on the step `safe` ends this sequence too, and `requires: [safe]` on `output` skips only that step. With calls inside calls, write it at each level.

An error is different. It stops the run by itself, because `on_error` is `stop` at every level unless you change it. A [profile](profiles.md) with `on_fail: stop` at the top applies it to the called sequences too.

## Good to know

- **A call can be required like a step.** With `requires: [rail_3v3]` on the second call, all its steps are skipped if anything in the first one failed.
- **What stops, skips or carries on** is explained in [Order, dependencies and stopping](order-dependencies-and-stopping.md).
- **The two calls save [the same reading name](../fundamentals/what-makes-results-comparable.md#the-same-measurement).** Both are `v_out` above. The step they're in and the inputs beside them tell them apart, so give each call a name that means something.
- **`testerkit show` leaves the call's name off its steps.** You see `rail_3v3`, then `output`. The step belongs to the call above it.

Every key of a call step is in the [configuration reference](../reference/configuration.md).
