# Retries

A retry runs a test again when it went wrong, before the run moves on.

Some errors don't repeat, such as an instrument that misses one reply. Without a retry, that error ends the test, and the unit has to be tested again. With one, the test gets another attempt, and the run records both.

If a test often needs its retry, look for the cause. For a rail that is slow to settle, wait until it has settled instead.

## Retry settings

This test tries again when the meter doesn't reply and its driver raises an error:

```python
# tests/test_rail.py
import pytest

@pytest.mark.testerkit_retry(max_retries=2, delay=0.5, when="errored")
def test_rail(dmm, verify):
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

| Setting | What it does | Default |
|---|---|---|
| `max_retries` | Extra attempts after the first. `2` means up to three in total. | `0` |
| `delay` | Seconds to wait before each retry. | `0` |
| `when` | `errored` retries when something broke and there's no verdict. `failed` retries a missed limit or a false [`assert`](https://docs.pytest.org/en/stable/how-to/assert.html#asserting-with-the-assert-statement). | both |

Here the meter doesn't reply, then reads 3.31 V half a second later:

```text
tests/test_rail.py::test_rail RERUN
tests/test_rail.py::test_rail PASSED
1 passed, 1 rerun
```

If the meter never replies, the test ends errored after the third attempt.

With `when="errored"`, a reading of 3.12 V fails at once, because the reading is valid. Retrying a failed limit gives a unit near its limit more chances to pass.

## Recorded attempts

Every attempt is saved, including those before the one that passed:

| Attempt | `step_retry` | `v_rail` | Outcome |
|---|---|---|---|
| First | 0 | none: `TimeoutError: no reply from the DMM` | errored |
| Retry | 1 | 3.31 V | **passed** |

The last attempt decides the result, so this run **passed**.

First-pass yield looks at the result of each unit's first run, so a unit that passes on a retry still counts as a first-pass success. A retest, a new run of the same unit, doesn't. [Rolled yield (RTY)](../../reference/operator-ui/metrics.md) counts every attempt, so the first try makes it look worse. Use [Find flaky tests](../data/find-flaky-tests.md) to see which tests only pass the second time.

## Configuration files

One bench may have an older meter that misses more replies. Put the retry in a [sequence](sequences.md) or a [profile](profiles.md), and you can change it without editing the test.

```yaml
# sequences/rail_check.yaml
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    retry: {max_retries: 2, delay: 0.5, when: errored}
```

```yaml
# profiles/old_meter.yaml
description: Bench with the old meter
sequence: rail_check
steps:
  rail:
    retry: {max_retries: 3, delay: 0.5, when: errored}
```

Choose the profile when you run: `pytest --test-profile old_meter`.

A step's `retry` replaces the whole one in the test, `when` included. A profile's replaces both. `max_retries: 0` turns retries off; leaving `retry` out keeps the setting it would have replaced.

## Special cases

- **`errored` covers any error,** including a typo in the test. A typo costs you the extra tries, then ends errored as it should. An empty reading counts too: if the driver returns nothing, the step is [errored](../../concepts/execution/outcomes.md) and gets another try.
- **`measure` never triggers a retry on its value.** It records a reading without judging it. Use [`verify`](writing-tests.md) when an out-of-limit reading should count as a failure.
- **A [sweep](vector-expansion.md) retries only the vector that went wrong.** If the meter misses a reply at 5.0 V, out of 4.5, 5.0 and 5.5 V, only 5.0 V runs again. A test that [loops over its own vectors](vector-expansion.md) starts again from the first one.
- **Only fixtures created for that test are set up again.** A fixture that pytest [shares between tests](https://docs.pytest.org/en/stable/how-to/fixtures.html#scope-sharing-fixtures-across-classes-modules-packages-or-session) keeps its state, so a supply it turned on stays on.
- **[`on_fail: stop`](sequences.md) waits for the retries.** The run stops only if the last attempt fails. In a sequence, a step that still errors on its last attempt stops the run by default.
- **A run that somebody stops is never retried.** Neither is a cancelled [prompt](operator-prompts.md) or one that times out.
