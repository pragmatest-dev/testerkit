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

The value is a number above zero. You can write it on a `test` or `action` step, or at the top of a sequence or a [profile](../profiles/profiles.md) for all their tests and actions. The step's own value comes first, then the profile's, then the sequence's. `null` removes an inherited limit.

A limit at the top applies to each step by itself, also to those in `setup` and `cleanup`.

**A limit at the top also cuts off cleanup steps.** A switch-off that takes longer is interrupted, and the output can stay on. Give every cleanup step a longer `timeout_seconds` of its own.

A step that calls another sequence can't have a limit. Set it on the steps inside. In a prompt, `timeout_seconds` has another meaning: how long to wait for the operator. [Prompts](../tests/prompts.md) explains it.

## Counted time

The limit is for one attempt at one [vector](../tests/sweeps.md#vector). With a limit of 10 seconds, three vectors and one [retry](../tests/retries.md), the step can take up to 60 seconds, plus the delay between attempts.

Only the time in the test or action itself counts. This time doesn't:

- **Fixtures.** The setup and teardown of the step's [pytest fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are) have no limit.
- **`setUp` and `tearDown`** of a [`unittest.TestCase`](steps.md#test-target), with its cleanups. The limit is for the method alone.
- **A wait for an instrument** that another run is using, before the step starts.
- **A wait for a person.** While a prompt is open, the clock stands still, then goes on with the time that was left.
- **A debugger.** While one is attached, the limit doesn't apply, so you can [stop at a breakpoint](../tests/debug-a-test.md).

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
