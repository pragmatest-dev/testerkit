# Write a test

A good bench test does four things: it sets the conditions, waits until they're true, takes a reading and judges it. Afterwards the bench is safe, also when the unit is bad.

The last part is the one people miss. A test that turns the supply off on its last line leaves it on for every bad board, because a failed `verify` ends the test there.

New to Python? The first five chapters of the [Python tutorial](https://docs.python.org/3/tutorial/index.html) are enough for these pages. New to pytest? Read [The pytest you need](../get-started/the-pytest-you-need.md) first.

## Start with one reading

```python
# tests/test_rail.py
def test_rail(powered, dmm, verify):
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

- **`dmm`** comes from your [station](../set-up-the-bench/stations.md).
- **`verify`** saves the reading with its limit and judges it. [Record a value](record-a-value.md) has the other ways to save something.
- **`powered`** turns the board on and off. You write that one yourself.

## Turn the board off, whatever happens

Put the power in a pytest fixture, not in the test:

```python
# tests/conftest.py
import pytest


@pytest.fixture
def powered(psu):
    try:
        psu.set_voltage(5.0)
        psu.enable_output()
        yield psu
    finally:
        psu.disable_output()
```

The test runs at `yield`. What comes after `finally` runs when the test is over, whether it passed, failed or broke ([pytest: cleaning up with yield](https://docs.pytest.org/en/stable/how-to/fixtures.html#yield-fixtures-recommended)). The `try` covers one more case: if `enable_output` itself raises an error, the output is still turned off. Without it, an error before `yield` skips the cleanup.

Here is a bad board. The supply in this example prints what it does, and `pytest -v -s` shows it:

```text
tests/test_rail.py::test_rail psu output on
FAILED
psu output off

E   testerkit.execution.verify.LimitFailure: v_rail = 3.05 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
```

The same test with `psu.disable_output()` on its last line, and the same board:

```text
tests/test_naive.py::test_naive psu output on
FAILED
```

The output is still on when the operator reaches for the board.

In a [sequence](sequences.md#turn-things-on-and-off) you can use `setup` and `cleanup` for this.

## Make one test per question

When `verify` fails, nothing below it runs. Two readings in one test means that a bad first one hides the second. Make them two tests, and share the power so the board isn't switched off in between:

```python
# tests/test_rails_class.py
import pytest


class TestRail:
    @pytest.fixture(scope="class")
    def powered(self, psu):
        try:
            psu.set_voltage(5.0)
            psu.enable_output()
            yield psu
        finally:
            psu.disable_output()

    def test_output(self, powered, dmm, verify):
        verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})

    def test_input_current(self, powered, psu, verify):
        verify("i_in", psu.measure_current(), limit={"high": 0.5, "unit": "A"})
```

`scope="class"` means one power-up for all tests in the class ([pytest: sharing a fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#scope-sharing-fixtures-across-classes-modules-packages-or-session)). On the bad board you now get both answers:

```text
tests/test_rails_class.py::TestRail::test_output psu output on
FAILED
tests/test_rails_class.py::TestRail::test_input_current PASSEDpsu output off

1 failed, 1 passed
```

## Say when the bench is wrong, not the unit

A lid left open says nothing about the board. Raise an error and don't use `verify`:

```python
    if not bench.lid_closed():
        raise RuntimeError("the lid is open")
```

pytest prints `FAILED` for this too, but the saved run says **errored**, so you know to fix the bench and test the unit again. [Outcomes](../fundamentals/outcomes.md) has the difference.

## Wait until it's ready

A rail needs time to settle and a board needs time to boot. A fixed sleep is too long for most boards and too short for a few. Ask again and again until the answer is yes, and give up after a while, or a dead board holds the bench all day. TesterKit has nothing built in for this, and it takes a few lines of Python:

```python
# tests/waiting.py
import time


def wait_until(ready, timeout, every=0.1):
    """Call ready() until it says yes. False if it never does within timeout seconds."""
    end = time.monotonic() + timeout
    while not ready():
        if time.monotonic() > end:
            return False
        time.sleep(every)
    return True
```

```python
# tests/test_ready.py
from waiting import wait_until


def test_rail(powered, dmm, verify):
    wait_until(lambda: dmm.measure_dc_voltage() > 3.2, timeout=2)
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})


def test_boot(powered, console):
    assert wait_until(lambda: "login:" in console.read(), timeout=20), "no login prompt after 20 s"
```

`lambda:` makes a small function of what follows it, so that `wait_until` can ask more than once.

`test_rail` goes on after the two seconds either way, and `verify` judges the rail. A bad board then has its reading saved:

```text
E   testerkit.execution.verify.LimitFailure: v_rail = 3.05 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
```

A board that never boots has no reading, so `assert` fails it. If you wait for the bench, such as a chamber, use `if not wait_until(…): raise RuntimeError(…)`, because that says nothing about the unit.

## Then let it grow

| When you want to | Read |
|---|---|
| Test at several voltages or temperatures | [Sweeps](sweeps.md) |
| Change limits without touching Python | [Sequences](sequences.md) |
| Ask again when a meter misses a reply | [Retries](retries.md) |
| Ask the operator something | [Operator prompts](operator-prompts.md) |
| Run it at your desk | [Mock instruments](mock-instruments.md) |
| Stop in the middle and look at the bench | [Debug a test](debug-a-test.md) |
| Load firmware first | [Program the board](program-the-board.md) |

## Good to know

- **Read the instrument, don't trust the setting.** `psu.set_voltage(5.0)` says what you asked for. If the input voltage matters, measure it, and [at the pin](../fundamentals/how-far-to-trust-a-result.md#where-the-reading-is-taken).
- **A test must not need the one before it,** unless it says so. Anyone can run one test alone. In a sequence, [`requires`](order-dependencies-and-stopping.md#skip-what-cant-work) says it.
- **The unit remembers too.** Heat or charge that one test leaves behind changes the next reading. If a test passes alone and fails in the sequence, look at what ran before it.
- **Station instruments stay as the last test left them.** They connect once for the whole run. Set everything you rely on.
- **A Python fake such as `MagicMock` isn't seen by TesterKit.** The run looks real. Use [mock instruments](mock-instruments.md).

Every pytest fixture TesterKit gives you is in the [fixtures reference](../reference/pytest/fixtures.md).

WAITS: phases. In `production`, a `verify` without a limit will be an error; in `development` it will be saved as done. The examples here have limits.
