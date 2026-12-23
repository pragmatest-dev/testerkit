# Retries

A retry runs a failed test again before the run moves on.

Good units sometimes fail for reasons that pass on their own: a rail is slow to settle, or a meter misses a reply. Without a retry, that unit is recorded as a failure and someone has to test it again. With one, the test gets another try and the run keeps a record of both.

A retry is for the occasional miss. If a test often needs one, fix the cause.

## Add a retry

Say most boards have a steady 3.3 V rail by the time you measure it, but a few need another half second. You could wait longer on every board, and slow them all down. A retry waits only when a board needs it.

```python
# tests/test_rail.py
import pytest

@pytest.mark.testerkit_retry(max_retries=2, delay=0.5)
def test_rail(dmm, verify):
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

| Setting | What it does | Default |
|---|---|---|
| `max_retries` | Extra attempts after the first. `2` means up to three in total. | `0` |
| `delay` | Seconds to wait before each retry. | `0` |

Here the rail reads 3.12 V, then 3.31 V half a second later:

```text
tests/test_rail.py::test_rail RERUN
tests/test_rail.py::test_rail PASSED
1 passed, 1 rerun
```

If every attempt fails, the test fails.

### Try it: when does it stop?

You decide what the bench does on each attempt. The board below is good, but its rail needs two extra tries. Set `max_retries` to 1 and it fails, because the test runs out of tries first.

<!-- widget: retry -->

## What gets recorded

A test that passes on its second try can be an early sign of trouble, so TesterKit doesn't hide the first one. Every attempt is saved:

| Attempt | `step_retry` | `v_rail` | Outcome |
|---|---|---|---|
| First | 0 | 3.12 V | failed |
| Retry | 1 | 3.31 V | **passed** |

The last attempt decides the result, so this run **passed**.

First-pass yield looks at the result of each unit's first run, so a unit that passes on a retry still counts as a first-pass success. [Rolled yield (RTY) and DPMO](../analyze-results/yield-and-metrics.md#rolled-yield-rty) count every attempt, so the failed first try makes both look worse. Use [Find flaky tests](../analyze-results/find-flaky-tests.md) to see which tests only pass the second time.

## Set it outside the test

One bench may need more patience than another. Put the retry in a [sequence](sequences.md) or a [profile](profiles.md), and you can change it without editing the test.

```yaml
# sequences/rail_check.yaml
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    retry: {max_retries: 2, delay: 0.5}
```

```yaml
# profiles/slow_bench.yaml
description: Slow bench
sequence: rail_check
steps:
  rail:
    retry: {max_retries: 3, delay: 0.5}
```

Choose the profile when you run: `pytest --test-profile slow_bench`.

A step's `retry` replaces the one in the test. A profile's replaces both. `max_retries: 0` turns retries off; leaving `retry` out keeps the setting it would have replaced.

## Good to know

- **Any failure is retried,** including a timeout or a typo in the test. A typo costs you the extra tries, then fails as it should. The exception is an empty reading: if the meter returns nothing, the step is [errored](../fundamentals/outcomes.md) without another try.
- **`measure` never triggers a retry on its value.** It records a reading without judging it. Use [`verify`](record-a-value.md) when an out-of-limit reading should count as a failure.
- **A [sweep](sweeps.md) retries only the vector that failed.** If 5.0 V fails out of 4.5, 5.0 and 5.5 V, only 5.0 V runs again. A test that loops over [`vectors`](sweeps.md#good-to-know) itself starts again from the first vector.
- **Only fixtures created for that test are set up again.** A module or session fixture keeps its state, so a supply it turned on stays on.
- **[`on_fail: stop`](order-dependencies-and-stopping.md#stop-the-run) waits for the retries.** The run stops only if the last attempt fails. In a sequence, a step that still errors on its last attempt stops the run by default.
- **A run that somebody stops is never retried.** Neither is a cancelled [prompt](operator-prompts.md) or one that times out.

WAITS: Y224. `when: failed` or `when: errored` will choose what is retried; left out, both are. Add it to the settings table: `when` / Retry only after a missed limit or a false `assert` (`failed`), or only after any other error (`errored`) / both. It replaces `on`, which these pages don't teach.

OPEN: With `when`, is an empty reading retried? It is saved as errored, and today it gets no other try. Y224 doesn't say.
