# Called sequences

A sequence can run another [sequence](sequences.md) as one of its steps. For example, the sequences of two boards both call `power_up`, which switches the supply on and checks the input current.

The called sequence is one file with its own steps and limits. Without a call, every board's sequence needs its own copy of those steps, and a change has to be made in each copy. Steps that only one sequence uses don't need a file of their own.

## Call

A step with the key `sequence` is a call. Its value is the name of a file in the same `sequences/` folder, without `.yaml`. This is the called sequence:

```yaml
# sequences/power_up.yaml
params:
  supply: 5.0        # V
  max_current: 0.2   # A

steps:
  - name: power_on
    action: tests/bench.py::power_on
    params:
      vin: {param: supply}
  - name: input_current
    test: tests/test_power_board.py::test_input_current
    limits:
      i_in: {low: 0.0, high: {param: max_current}, unit: A}
```

- `params` at the top declares its [parameters](parameters.md), `supply` and `max_current`, with their default values. `{param: supply}` uses the value.
- `power_on` is an [action](actions.md), a function in your project that sets the supply to `vin` and switches it on.
- `test_input_current` is a test in your project that judges the board's input current as `i_in`.

Two boards call it. The first is powered from 5 V, the default:

```yaml
# sequences/usb_board.yaml (under setup:)
  - name: power_up
    sequence: power_up
```

The second needs 12 V and has another current limit:

```yaml
# sequences/motor_board.yaml (under setup:)
  - name: power_up
    sequence: power_up
    params:
      supply: 12.0
      max_current: 0.1
```

[Reuse a sequence](reuse-a-sequence.md#call-step) shows a whole caller.

**On a real bench, a call to `power_up` powers the board.** A caller that passes nothing gets the defaults, so choose defaults that no board is damaged by.

`power_up` has no cleanup, because the board has to stay powered after the call. Each caller switches the supply off in its own [`cleanup`](setup-and-cleanup.md). **Don't run `power_up` by itself on a real bench,** because the supply stays on.

## Call parameters

A call sets only the parameters that the called sequence declares. Another name is refused before the first step (messages here have a shortened path, and `steps.` can stand for a step of any list):

```text
sequences/motor_board.yaml: steps.power_up.params.voltage: step 'power_up' passes `voltage`, which `power_up` does not declare
  Fix: use one of its params: max_current, supply
```

A call also can't state settings for the steps inside, such as `limits` or `retry`. Its `timeout_seconds` is the [time limit of the called sequence](timeouts.md#sequence-limit) as a whole. In this message, `setup.0` is the first step under `setup`:

```text
sequences/motor_board.yaml: setup.0.limits: a call step cannot set `limits:`; the called sequence sets its own
  Fix: set `limits:` in the called sequence, or pass a value through its `params:`
```

So a limit that differs between boards gets a parameter, as `max_current` does for `i_in`.

Besides `params`, a call takes `sweeps`, `roles`, `requires`, `skip`, `on_fail`, `on_error`, `timeout_seconds` and `description`. `roles` gives the called sequence another instrument for a [role](../stations/roles.md).

A called sequence can call others. A sequence that ends up calling itself is refused.

## Call result

The call is a step with an outcome of its own, the [most severe](../runs/outcomes.md#run-outcome) of the steps inside: `errored` before `failed`, `failed` before `passed`. With `max_current: 0.04` in `motor_board.yaml`, the input current fails, and so does the call:

```text
Step Results:
   0. power_up [setup]: failed
   1. power_on [main]: done
   2. input_current [main]: failed (1 measurements)
   3. rail_3v3 [main]: skipped
      step 'rail_3v3' not run: setup step 'power_up' failed
   4. power_off [cleanup]: done
```

The word in brackets is the list a step is in, seen from its own sequence. Here the call is in `setup`, so its failure skips the steps after it.

For a call in `steps`, `on_fail` and `on_error` decide. [Failures and errors](failures-and-errors.md#setting-precedence) says what a stop inside the call does to the calling sequence.

## Call defaults

Settings at the top of a sequence, such as `limits`, apply to its own steps, never to a sequence it calls. If `motor_board.yaml` had a limit for `i_in` at the top, `power_up` would still use its own.

A [profile](../profiles/write-a-profile.md#step-overrides) can change a step inside a call. It names the step by its path.

## Step paths

A step inside a call has the call's name before its own: `power_up/input_current`. `testerkit show` prints the paths with `-v`:

```text
   0. power_up [setup]: passed
   1. power_up/power_on [main]: done
   2. power_up/input_current [main]: passed (1 measurements)
   3. rail_3v3 [main]: passed (1 measurements)
   4. power_off [cleanup]: done
```

[Steps](steps.md#step-path) explains the path.

## Related pages

- [Reuse a sequence](reuse-a-sequence.md): write one, call it with other values, and sweep the call.
- [Parameters](parameters.md): how values reach a step.
- [Setup and cleanup](setup-and-cleanup.md): what runs when a call stops.
