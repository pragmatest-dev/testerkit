# Retries

A retry runs a test again when it went wrong, such as when an instrument didn't reply. Each time it runs is an attempt. This test of a 3.3 V supply rail, from the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), breaks on its first attempt and passes on its second:

```python
# tests/test_rail.py (excerpt)
_attempts = [0]


@pytest.mark.testerkit_retry(max_retries=2, delay_seconds=0.05)
def test_intermittent_glitch(verify, psu, dmm) -> None:
    """First execution raises; retry catches it; the retry passes.

    ``pytest -v`` shows ``RERUN`` followed by ``PASSED``. Drop the
    marker and the same test errors out on the original execution.
    """
    _attempts[0] += 1
    if _attempts[0] == 1:
        raise OSError("simulated VISA timeout")
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage(), limit=V_RAIL)
```

[pytest](https://docs.pytest.org/en/stable/), a testing library, runs the test. `testerkit_retry` is a [marker](https://docs.pytest.org/en/stable/how-to/mark.html), a label above a test that pytest reads. `_attempts` counts them, so that the first one raises an error.

The arguments are [fixtures](tests.md#arguments), functions that prepare something for a test. `psu`, the power supply, applies 5 V, and `dmm`, the multimeter, reads the rail. `conftest.py`, pytest's file for shared definitions, defines both as [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. `verify`, from TesterKit, saves the reading and judges it against `V_RAIL`, a limit of 3.2 to 3.4 V defined at the top of the file. The supply stays on; [Write a test](write-a-test.md) shows a safe end.

By default, TesterKit retries nothing. Without the marker, this one error makes the whole [run](../runs/runs.md), the results of testing one unit once, end as errored: something broke before the unit was judged.

The marker also retries a reading outside its limit, so a unit near its limit can pass on a later attempt. With `when="errored"`, a failed reading alone causes no retry.

## Retry settings

- **`max_retries`** is the number of extra attempts: with 2, the test runs at most three times.
- **`delay_seconds`** is the wait before each retry, in seconds.
- **`when`** is what to retry: `errored` or `failed`; without it, both.

A [sequence](../sequences/sequences.md), the YAML file that lists what to run, or a [profile](../profiles/profiles.md), a file of run settings, can hold them too. [Retry a step](retry-a-step.md) shows each place and which one applies.

## Failed or errored

A test that goes wrong is recorded as failed or errored:

- **failed**: a reading was outside its limit, an `assert`, Python's own check, was false in the test, or the test called `pytest.fail()`.
- **errored**: another error stopped the test, one of its fixtures broke, or `verify` got no value.

An attempt with a failed reading and then an error in the test counts as errored. To retry only errors, set `when` to `errored`:

```python
# tests/test_rail.py (the changed line)
@pytest.mark.testerkit_retry(max_retries=2, delay_seconds=0.05, when="errored")
def test_intermittent_glitch(verify, psu, dmm) -> None:
    ...  # the body stays the same
```

With the multimeter set to 3.12 V, the failed reading isn't retried, although one retry is left. TesterKit's `show` command prints, in part:

```text
  Outcome: failed

Step Results:
   0. test_intermittent_glitch: errored
      OSError: simulated VISA timeout
   0. test_intermittent_glitch: failed (1 measurements)
```

The first line is the outcome of the run. Each attempt is saved as a step, the record of a test that ran. Both have the number 0, as attempts of the same test.

`measure` saves a reading without judging it, so the value never causes a retry.

## Recorded attempts

For the first example, `show` prints:

```text
  Outcome: passed

Step Results:
   0. test_intermittent_glitch: errored
      OSError: simulated VISA timeout
   0. test_intermittent_glitch: passed (1 measurements)

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

Each attempt keeps its readings and the message of an error that stopped the test, so a failed reading stays in the results when a retry passes.

**The last attempt decides** the outcome of the test. No other test ran here, so the run passed.

A [sweep](sweeps.md) runs a test under several sets of conditions, called vectors, such as 4.5 V with 0.1 A. Only the vector that went wrong is retried, or the whole loop when the test [loops over the vectors itself](sweeps.md#loop-owner).

## Reserved instruments

When several units are tested at once, they can share an [instrument](../stations/instruments.md) listed in the station file, the description of the test bench. A test [reserves](../stations/reservation.md) the shared instruments it takes, and tests of the other units wait until its last attempt has ended, `delay` included.

**A retry doesn't reset an instrument,** so set each one to a known state at the start of the test. A retry prepares a fixture again if it is made for each test. One that several tests share is prepared again only if it broke. `psu` is shared, so a supply that one attempt switched on is still on in the next.

## Retry versus retest

A retry happens inside a run. A retest is a new run of the same unit. [First-pass yield](../analysis/yield.md) is the share of units that passed on their first attempt, with or without a retry. A unit whose first run failed on a reading counts as not passed, even if it passes a retest. So does a unit whose first run errored, also before its first reading.

## Related pages

- [Retry a step](retry-a-step.md): set retries in code, in a sequence and in a profile.
- [Outcomes](../runs/outcomes.md): every outcome, and which one a run gets.
- [Retest rate](../analysis/retest-rate.md): how often units are tested again.
- [Flaky tests](../analysis/flaky-tests.md): find the tests that pass only after a retry.
- [Sequence file](../reference/sequence-file.md): the `retry` setting of a step.
