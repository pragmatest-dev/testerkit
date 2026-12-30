# Failures and errors

When a [step](steps.md) goes wrong, two settings decide whether the sequence goes on: `on_fail` for a step that failed, such as a rail at 3.05 V, and `on_error` for one that errored, such as a multimeter that didn't reply. Each is `continue` or `stop`.

They are separate because a failed reading is a result, and later readings can still be useful. After an error, the state of the bench is unknown.

**If a failure makes it unsafe to stay powered, set `on_fail: stop`.**

## Failed and errored

- **`failed`:** a reading was outside its limit, an `assert` was false, an expected error or warning didn't come, the operator's answer to a [prompt](../tests/prompts.md) missed its limit, or the test called `pytest.fail()`. **`pytest.fail()` doesn't end the sequence by itself: write `on_fail: stop` on the step for that.**
- **`errored`:** something else broke. Examples are an exception from a driver, a reading of `None`, or a step that ran past its [time limit](timeouts.md). When the [limit of a sequence](timeouts.md#sequence-limit) runs out, nothing more of that sequence starts but its cleanup steps, whatever `on_error` says on its steps.

pytest prints `FAILED` for both, or `ERROR` if a fixture broke. TesterKit's [results](../runs/outcomes.md) tell them apart.

## Protection checks

A protection check passes when the unit refuses what would damage it. If it doesn't refuse, the step is `failed`, and the sequence goes on. To stop there, write `on_fail: stop` on the step, whichever way the test checks it:

```python
# tests/test_protection.py
def test_refuses_overvoltage(supply):
    with pytest.raises(ValueError):
        supply.set_voltage(30)
```

```yaml
# sequences/power_board.yaml (under steps:)
  - name: refuses_overvoltage
    test: tests/test_protection.py::test_refuses_overvoltage
    on_fail: stop
```

## Default behavior

Without a setting, a sequence goes on after a failure and stops after an error. In the [warm board sequence](dependencies.md#requirement), `rail` is followed by `input_current` and by `burn_in`, which [requires](dependencies.md) `rail`. After an error in `rail`, the results are:

```text
Step Results:
   0. power_on [setup]: done
   1. rail [main]: errored
      OSError: no reply from the meter
   2. input_current [main]: not_started
      run stopped after `rail` errored (on_error: stop)
   3. burn_in [main]: not_started
      run stopped after `rail` errored (on_error: stop)
   4. rail_warm [main]: not_started
      run stopped after `rail` errored (on_error: stop)
   5. power_off [cleanup]: done
```

`not_started` means that the run ended before the step's turn. The cleanup steps still switch the supply off.

Steps in `setup` and `cleanup` have [rules of their own](setup-and-cleanup.md#failure-by-list).

## Stop setting

To stop the run when a step fails, write `on_fail: stop` on it:

```yaml
# sequences/warm_board.yaml (under steps:)
  - name: rail
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    on_fail: stop
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

To go on after an error, write `on_error: continue`. **The supply then stays on and the next steps run.** Use it only where that is safe.

This is what each setting on `rail` does:

| `rail` | Setting | `input_current` | `burn_in` | `power_off` | Run |
|---|---|---|---|---|---|
| failed | none | runs | skipped | runs | `failed` |
| failed | `on_fail: stop` | not started | not started | runs | `failed` |
| errored | none | not started | not started | runs | `errored` |
| errored | `on_error: continue` | runs | skipped | runs | `errored` |

The settings decide what runs next. They don't change the outcome of the step or of the run.

If a step has a [retry](../tests/retries.md), the settings apply after its last attempt. If a step fails and also errors, for example because a fixture breaks after the reading, the run stops if either setting says `stop`.

## Setting precedence

Both settings can also be at the top of a sequence or a [profile](../profiles/profiles.md). At the top of a profile they [need a sequence](../profiles/write-a-profile.md#profiles-without-sequences). The first of these that states the setting applies:

1. the step, or the profile's entry for the step
2. the top of the profile
3. the top of the sequence
4. the default

So with `on_fail: stop` at the top of the sequence, one step can still say `on_fail: continue`. `null` brings back the default.

A step can call [another sequence](called-sequences.md). Each sequence then decides from its own steps:

- A stop inside the called sequence ends only the call. Its own cleanup steps run.
- `on_fail` and `on_error` on the calling step then decide whether the calling sequence goes on.
- What you write at the top of the calling sequence doesn't apply inside the called one. What you write at the top of a profile does.

**`on_fail: stop` in a called sequence doesn't stop the run.** If the steps after the call must not run either, write `on_fail: stop` on the calling step too.

## Sweeps

A [sweep](../tests/sweeps.md) runs a test once for each vector:

- By default, a failed vector doesn't keep the others from running.
- With `on_fail: stop`, the first failed vector ends the sweep, and the run with it.
- An error at one vector also ends the sweep and the run, unless the step has `on_error: continue`.

A missed limit has the same effect in a test that [loops over `vectors`](../tests/sweeps.md#loop-owner), the TesterKit fixture that hands a test its sweep values.

## Related pages

- [Control the flow](control-the-flow.md): try the settings in one sequence.
- [Dependencies](dependencies.md): skip only the steps that need the failed one.
- [Timeouts](timeouts.md): turn a step that hangs into an error.
- [Setting precedence](../configuration/setting-precedence.md): the order for all settings.
