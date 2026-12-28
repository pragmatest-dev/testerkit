# Timeouts

A timeout is the longest time a [step](steps.md) may take, such as 10 seconds for a voltage reading. A step that takes longer is interrupted and ends as `errored`.

A step has no time limit unless you set one. If an instrument never replies and its driver has no timeout of its own, the step waits until you stop the run.

## Time limit

`timeout_seconds` sets the limit, here 10 seconds for `rail` in the [warm board sequence](dependencies.md#requirement):

```yaml
# sequences/warm_board.yaml (under steps:)
  - name: rail
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    timeout_seconds: 10
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

The value is a number above zero. **It limits what you write it on.**

| Written | Limits |
|---|---|
| on a `test` or `action` step | one attempt at one [vector](../tests/sweeps.md#vector) of that step |
| at the top of a sequence | the whole sequence |
| on a step that [calls a sequence](called-sequences.md) | one pass of the called sequence |
| at the top of a [profile](../profiles/profiles.md) | the whole sequence you run, in place of the value at its top |
| under `steps:` in a profile | the step it names, in place of the step's value |

A value at the top is not a default for the steps. A step has a limit of its own only where its entry states one.

The value on a call comes before the one at the top of the called file, and `null` removes that one.

In a prompt, `timeout_seconds` has another meaning: how long to wait for the operator. [Prompts](../tests/prompts.md) explains it.

## Sequence limit

Here the sequence may take 10 minutes, and the called sequence `warm_board` 5 of them:

```yaml
# sequences/power_board.yaml
timeout_seconds: 600
steps:
  - name: rail
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    timeout_seconds: 10
  - name: warm_checks
    sequence: warm_board
    timeout_seconds: 300
```

The time of a sequence starts before its first setup step and ends when its last step under `steps:` ends. Every [sweep](../tests/sweeps.md), [retry](../tests/retries.md) and delay in it counts, and so do the setup and teardown of [fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are). With sweeps on the call, each pass has the full time. Sweeps inside the called file share one time.

A module fixture is torn down with the last step before the run leaves its test file, and a session fixture with the last step of the run, so that teardown counts unless the step is a cleanup step.

When the time is up:

- The step that is running is interrupted once and is `errored`. So is a step whose fixtures are still being set up. A teardown is never interrupted. The message names the sequence:

  ```text
  sequence 'power_board' ran past its limit of 600 s (`timeout_seconds`)
  ```

- The steps after it don't start: they are `never_ran`, with that message. `on_error: continue` on a step doesn't go on inside the sequence.
- For the sequence you run, the run is `errored`. For a called sequence, the calling step is `errored`, and its [`on_error`](failures-and-errors.md) decides whether the caller goes on.

The limit also ends a delay between two attempts: no further attempt starts, the step is `errored`, and its fixtures are torn down as usual. With a `flaky` marker in your code, the delay you give the marker runs to its end first.

A limit can run out where there is nothing to interrupt, in a teardown or between two steps. The run or the calling step is `errored` all the same, also when no step is left to start. pytest then exits with an error code.

**Cleanup steps are never cut off by a sequence's limit,** also not those of a called sequence. A cleanup step's own `timeout_seconds` still applies. A call under `cleanup:` is a cleanup step too, so the value at the top of the called file doesn't apply there. Only a value on that call does.

Several limits can run at once: the step's, the called sequence's and the caller's. The first one to run out counts.

## Counted time

The limit of a step is for one attempt at one vector. With a limit of 10 seconds, three vectors and one retry, the step can take up to 60 seconds, plus the delay between attempts.

Only the time in the test or action itself counts for a step's limit. These don't:

- **Fixtures.** The setup and teardown of the step's fixtures have no limit of the step.
- **`setUp` and `tearDown`** of a [`unittest.TestCase`](steps.md#test-target), with its cleanups. The step's limit is for the method alone.

No limit counts these:

- **A wait for an instrument** that another run is using.
- **A wait for a person.** While a prompt is open, the clock stands still, then goes on with the time that was left.
- **A debugger.** While one is attached, limits don't apply, so you can [stop at a breakpoint](../tests/debug-a-test.md).

## Timeout result

Here a stand-in for the multimeter never replied to `rail`:

```text
Step Results:
   0. power_on [setup]: done
   1. rail [main]: errored
      step 'rail' ran past its limit of 10 s (`timeout_seconds`)
   2. input_current [main]: never_ran
      not started: run stopped after `rail` errored (on_error: stop)
   3. burn_in [main]: never_ran
      not started: run stopped after `rail` errored (on_error: stop)
   4. rail_warm [main]: never_ran
      not started: run stopped after `rail` errored (on_error: stop)
   5. power_off [cleanup]: done
```

A timeout is an error like any other, so by default the run stops. With [`on_error: continue`](failures-and-errors.md), it goes on.

`except Exception` doesn't catch a timeout. If a bare `except:` does, the step is still `errored`.

**TesterKit can interrupt only Python code.** If a call is stuck inside a vendor's library, the step ends when that call returns. On Windows, this includes any call that blocks, such as `time.sleep` or a read. Set a timeout in the driver too, so that the call returns. If the limit ends while a result is being saved, the step is interrupted right after the save.

## Timeout cleanup

A timeout interrupts the step once. Code in the test's `finally` then runs to its end, even if it takes longer than the limit. A second interruption could cut off a slow switch-off and leave an output on.

After that, the fixtures of the step are torn down, and the sequence's [cleanup steps](setup-and-cleanup.md) run.

**With Python 3.13, a `finally` can be skipped.** This can happen when it is in the same function as a `while` loop, and the run prints a warning at its start:

```text
testerkit: WARNING: on this Python an interruption (Ctrl-C, a step timeout) can skip a `finally` / `with` in the same function as a `while` loop; put safe states in fixture teardown or `cleanup:` steps; Python 3.12 or 3.14 avoid it
```

To avoid this, switch outputs off in a cleanup step or in a fixture's teardown.

## Related pages

- [Failures and errors](failures-and-errors.md): what runs after a timeout.
- [Setup and cleanup](setup-and-cleanup.md): leave the bench safe.
- [Control the flow](control-the-flow.md): try a time limit without hardware.
