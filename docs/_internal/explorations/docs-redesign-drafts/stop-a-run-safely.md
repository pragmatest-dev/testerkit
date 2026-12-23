# Stop a run safely

How to stop a run, and what may still be switched on afterwards. Read it before you test anything that can hurt a person or damage a board.

> **TesterKit is not a safety device.** It is a program on a PC, and a program can freeze, crash or lose power. Interlocks and emergency stops must be hardware that removes power on its own, even with the PC switched off.

## Stop it

Press **Ctrl-C** once, in the terminal where the run is. The step that's running is interrupted, cleanup runs, and the results are saved.

```text
sequences/board_check.yaml::soak ^C
Stop noted: the cleanup steps run once this step ends. Stopping again does not
skip it. Ctrl-\ ends the run now and skips the rest of cleanup.
FAILED
sequences/board_check.yaml::led SKIPPED (not started: the run is stopping)
sequences/board_check.yaml::power_off PASSED
```

pytest calls the interrupted step failed. TesterKit saves the step and the run as [terminated](outcomes.md): someone stopped it. That says nothing bad about the unit.

**Terminated doesn't mean safe.** It means cleanup was tried. Look at the `power_off` step, then at the supply itself, before you touch the board.

If nothing seems to happen, wait. A driver that's busy in its vendor's code can't be interrupted until that call returns, and the screen may stay silent until then. Pressing Ctrl-C again does no harm: it never skips cleanup.

## What stays on

TesterKit doesn't know what is safe for your bench, so it never switches an output off by itself. At the end of a run it closes the connection to each instrument by calling the driver's `disconnect()` or `close()`. Most supplies keep their output on when a connection closes.

Switching off is your code's job. This table says when your code gets the chance:

| What happens | Cleanup runs? | Connections closed? | Run saved as |
|---|---|---|---|
| A reading misses its limit | Yes | Yes | failed |
| A step errors or runs out of time | Yes | Yes | errored |
| Ctrl-C, once or many times | Yes | Yes | terminated |
| `kill <pid>` on a pytest run | Yes | Yes | terminated |
| **Ctrl-\\** (Linux and macOS) | **No** | Yes | aborted |
| **You close the terminal window**, or a remote login drops | **No** | **No** | aborted |
| **You stop `testerkit serve`** while a run it started is going | **No** | **No** | aborted |
| `kill -9`, or the system kills the process | **No** | **No** | aborted |
| The PC loses power | **No** | **No** | see below |

"Cleanup" is every step under `cleanup:` in a [sequence](sequences.md#turn-things-on-and-off), and the code after `yield` in a fixture.

An aborted run reads `RUNNING` until TesterKit notices that it ended, usually within a minute. After a power cut it can be missing from the list until you start another run in that project. It then reads `RUNNING` for 15 minutes or more.

These rows were tried on Linux with a simulated supply that remembers its output, except the power cut and the remote login, which follow from how the others behave. For the power cut, every TesterKit process was killed at once instead.

OPEN: closing the window leaves the bench on. Nothing in the decision log says whether that is intended.

## Put the switch-off where it always runs

Here is a mistake that looks fine:

```python
def test_rail(psu, verify):
    psu.output_on()
    verify("v_rail", psu.measure_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
    psu.output_off()
```

When the reading misses its limit, `verify` ends the test there. The last line never runs, and the supply stays on with a bad board attached.

**In a sequence,** use `setup` and `cleanup`:

```yaml
# sequences/board_check.yaml
setup:
  - {name: power_on, action: tests/bench.py::power_on}

steps:
  - {name: rail, test: tests/test_board.py::test_rail}
  - {name: soak, test: tests/test_board.py::test_soak}

cleanup:
  - {name: power_off, action: tests/bench.py::power_off}
```

**In plain pytest,** use a fixture. The code after `yield` runs when the test is over, however it ended ([more in the pytest docs](https://docs.pytest.org/en/stable/how-to/fixtures.html#yield-fixtures-recommended)):

```python
# tests/conftest.py
import pytest


@pytest.fixture
def powered(psu):
    try:
        psu.output_on()
        yield psu
    finally:
        psu.output_off()
```

The `try` matters. Without it, a stop or an error in `output_on()` itself skips the switch-off. If you switch on several things, [give each its own fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#safe-teardowns).

TesterKit differs from plain pytest here: in plain pytest, a second Ctrl-C cuts cleanup short and can leave the supply on. With TesterKit it doesn't.

**In the driver too, if that suits the instrument.** Ctrl-\\ skips your cleanup but still closes connections. If `disconnect()` switches the output off first, that case is covered as well:

```python
def disconnect(self):
    self.output_off()
    self.connection.close()
```

The output then goes off at the end of every run and every script that uses this driver.

Nothing you write in Python runs after a crash or a power cut. For those, use what the instruments offer, such as a current limit or an output that switches off when the PC stops talking, and your hardware interlock.

## When you can't wait

**Ctrl-\\** ends the run now. Use it when cleanup itself hangs and you're standing at the bench, ready to switch things off by hand.

```text
Ending the run now: the rest of cleanup was skipped.
```

In a danger, don't use the keyboard. Use the emergency stop.

## After an aborted run

Treat the bench as live.

1. Switch the outputs off at the instruments, or with a small script you keep ready:

   ```python
   # safe_off.py
   from testerkit import connect

   with connect("bench_1") as station:
       station.instrument("psu").output_off()
   print("supply is off")
   ```

2. Check with a meter, not with the screen.
3. Then look at the run. The readings taken before it ended are in `testerkit show <run_id>`. The step that was running is listed as `never_ran`, though it may well have touched the unit.

## Good to know

- **The operator screens have no Stop button for a run.** Only a [prompt](operator-prompts.md) has one. To stop a run started there, find its pytest process and use `kill <pid>`; cleanup then runs. Don't stop `testerkit serve` itself until the run has ended.
- **`kill <pid>` doesn't stop a script that uses `connect()`.** It closes the instruments, and the script carries on without them. Use Ctrl-C there.
- **If an instrument doesn't connect, no step runs and neither does cleanup.** Something you left on earlier stays on.
- **If one cleanup step breaks, the others still run.** The run is errored, or stays terminated if you stopped it.
- **Several units at once:** one Ctrl-C reaches every site, and the run waits until each has cleaned up. On Windows, a stop ends the sites without cleanup, and there is no Ctrl-\\.
- **With `pytest -n`,** each worker is ended 10 seconds after a stop, finished or not. Don't use it for tests that need longer to switch off.
- **Python 3.13 can skip a `finally`** in a function that also has a `while` loop, when a stop or a timeout lands in that loop. The start of the run warns you. Fixtures and `cleanup:` steps are not affected. Python 3.12 and 3.14 don't have the problem.
- **`pytest.exit()` and `--stepwise` end a sequence without its cleanup steps.** Use `on_fail: stop` or `-x`, which run them.

See also [Order, dependencies and stopping](order-dependencies-and-stopping.md) for stopping by rule, and [Several units at once](multiple-units.md).
