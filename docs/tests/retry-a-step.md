# Retry a step

At the end of this page, a test that breaks once runs again, with the retry set in code, in a sequence or in a profile. [Retries](retries.md) explains what counts as failed or errored and how a retry affects the results.

Work in a copy of the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), whose instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. Its `test_intermittent_glitch` breaks once on purpose.

## Retry settings

In code, set the retry with a marker above the test. Change the example's test to this; `_attempts` is the counter above it, and `powered_psu` is the fixture from [Write a test](write-a-test.md#safe-exit), which switches the supply off after each attempt:

```python
# tests/test_rail.py (excerpt)
@pytest.mark.testerkit_retry(max_retries=2, delay_seconds=0.05, when="errored")
def test_intermittent_glitch(verify, powered_psu, dmm) -> None:
    """Break on the first attempt and pass on the second."""
    _attempts[0] += 1
    if _attempts[0] == 1:
        raise OSError("simulated VISA timeout")
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

| Setting | What it does | Default |
|---|---|---|
| `max_retries` | Extra attempts after the first: 2 means at most three in total | 0 |
| `delay_seconds` | Seconds to wait before each retry | 0 |
| `when` | `errored` or `failed`: retry only that result | retries both |

With `when="errored"`, a reading outside its limit isn't retried, so a unit near its limit gets no extra chance to pass.

`testerkit_retry(2)`, without the name, is refused before any test runs:

```text
testerkit_retry takes named arguments only: write @pytest.mark.testerkit_retry(max_retries=2)
```

## Recorded attempts

`pytest -v tests/test_rail.py::test_intermittent_glitch` shows both attempts:

```text
tests/test_rail.py::test_intermittent_glitch RERUN                       [100%]
tests/test_rail.py::test_intermittent_glitch PASSED                      [100%]
```

`testerkit show` with the run's ID adds the reason for the retry:

```text
Step Results:
   0. test_intermittent_glitch: errored
      OSError: simulated VISA timeout
   0. test_intermittent_glitch: passed (1 measurements)
```

The last attempt decides, so the test passed.

## Configuration files

To change the retry without editing the test, set it on a step of a [sequence](../sequences/sequences.md):

```yaml
# sequences/rail_check.yaml
steps:
  - name: intermittent_glitch
    test: tests/test_rail.py::test_intermittent_glitch
    retry: {max_retries: 2, delay_seconds: 0.05, when: errored}
```

Run it with `pytest --sequence rail_check`.

A [profile](../profiles/profiles.md), a file of run settings, can change it again, for example for a bench with an older meter:

```yaml
# profiles/old_meter.yaml
description: Bench with the old meter
sequence: rail_check
steps:
  intermittent_glitch:
    retry: {max_retries: 3, delay_seconds: 0.5, when: errored}
```

Run it with `pytest --test-profile old_meter`. In a profile without a sequence, name the test itself under `steps`, here `test_intermittent_glitch`.

**The profile's `retry` replaces the step's, and the step's replaces the marker's.** In code, a marker on the test replaces one on its class. Each replaces the whole setting: a step with only `max_retries: 1` retries both failed and errored attempts without a delay, whatever the marker says.

- **To turn retries off,** set `max_retries: 0`.
- **To keep the setting from the weaker place,** leave `retry` out.

## Retry behavior

- **A mistake in the test's code is errored too,** such as a misspelled name. It uses up the retries, then the test ends errored.
- **`on_fail` and `on_error` wait for the retries.** They can stop the run only after the last attempt. In a sequence, a step that is still errored then stops the run by default.
- **A step's [time limit](../sequences/timeouts.md) applies to each attempt.** An attempt that runs too long is errored, so it is retried.
- **A run that you stop is not retried,** with Ctrl-C or with **Stop run** at a [prompt](prompts.md), a question to the operator.
- **An attempt starts with the instruments as the last one left them,** unless a fixture made for each test resets them, such as `powered_psu`.

## Related pages

- [Setting precedence](../configuration/setting-precedence.md): the order for the other settings.
- [Steps](../sequences/steps.md): the other settings of a step.
- [Profiles](../profiles/profiles.md): run settings for a bench or a stage.
- [Flaky tests](../analysis/flaky-tests.md): find the tests that pass only after a retry.
