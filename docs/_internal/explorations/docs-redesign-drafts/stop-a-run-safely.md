# Stop a run safely

How to stop a run, and what may still be switched on afterwards. Read it before you test anything that can hurt a person or damage a board.

> **TesterKit is not a safety device.** It is a program on a PC, and a program can freeze, crash or lose power. Interlocks and emergency stops must be hardware that removes power on its own, even with the PC switched off.

> **Draft note, remove before publishing.** Checked on main `4cdfcd39`, run 2026-12-23. Outputs are trimmed to the lines that matter. The rows of the table were tried on `87c5dabd`; Ctrl-C, Ctrl-\\, `kill` and a closed terminal again on `4cdfcd39`.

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

pytest calls the interrupted step failed. TesterKit saves the step and the run as [terminated](../fundamentals/outcomes.md): someone stopped it. That says nothing bad about the unit.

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
| **Ctrl-C in the terminal of `testerkit serve`**, while a run it started is going | Usually. **No**, if that terminal was opened only to run `serve` and switching off takes longer than about a second | The same | terminated, or aborted if cleanup was cut off |
| **`testerkit serve` is killed or crashes** while a run it started is going | Not then, see below | The same | what it ends as, or aborted |
| `kill -9` on the pytest process, or the system kills it | **No** | **No** | aborted |
| The PC loses power | **No** | **No** | see below |

"Cleanup" is every step under `cleanup:` in a [sequence](../build-tests/sequences.md#turn-things-on-and-off), and the code after `yield` in a fixture.

An aborted run reads `RUNNING` until TesterKit notices that it ended, usually within a minute. After a power cut it can be missing from the list until you start another run in that project. It then reads `RUNNING` for 15 minutes or more.

**When `testerkit serve` is gone, its run usually isn't.** It goes on with nobody watching, and cleans up when it ends. If it's waiting at a prompt, it keeps waiting, with the output on. Only if the terminal was opened just to run `serve`, for example by a shortcut, is the run killed too, without cleanup.

These rows were tried on Linux with a simulated supply that remembers its output, except the power cut and the remote login, which follow from how the others behave. For the power cut, every TesterKit process was killed at once instead.

WAITS: Y238 (decided, not built). Closing the terminal window, losing a remote login, or ending `testerkit serve` will do what Ctrl-C does: the run is terminated and its cleanup runs. Those rows of the table then say so, and the paragraph about `testerkit serve` goes. New advice: start a long run from the website or inside `tmux`, because a dropped remote login ends it.

## Put the switch-off where it always runs

A test that turns the supply off on its last line leaves it on for every bad board. When the reading misses its limit, `verify` ends the test there, and the last line never runs.

- **In a sequence,** use `setup` and `cleanup`. [Turn things on and off](../build-tests/sequences.md#turn-things-on-and-off) shows both, and why cleanup must work from any state.
- **In plain pytest,** use a fixture. [Turn the board off, whatever happens](../build-tests/write-a-test.md#turn-the-board-off-whatever-happens) has it. If you switch on several things, [give each its own fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#safe-teardowns).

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
3. Then look at the run. The readings taken before it ended are in `testerkit show <run_id>`. The step that was running is listed as **aborted**, with what it had measured. Later steps are listed as `never_ran`.

## Good to know

- **The operator UI has no Stop button for a run.** You can only cancel a [prompt](../build-tests/operator-prompts.md), which ends the run after cleanup. To stop a run started there, find its pytest process and use `kill <pid>`; cleanup then runs. Don't stop `testerkit serve` itself until the run has ended. If it has stopped, treat the bench as live, because the run may still be going. Don't trust a **passed** result from that run if any test is listed as `never_ran`.
- **`kill <pid>` doesn't stop a script that uses `connect()`.** It closes the instruments, and the script carries on without them. Use Ctrl-C there.
- **If an instrument doesn't connect, no step runs and neither does cleanup.** Something you left on earlier stays on.
- **If one cleanup step breaks, the others still run.** The run is errored, or stays terminated if you stopped it.
- **Several units at once:** one Ctrl-C reaches every site, and the run waits until each has cleaned up. On Windows, a stop ends the sites without cleanup, and there is no Ctrl-\\.
- **With `pytest -n`,** each worker is ended 10 seconds after a stop, finished or not. Don't use it for tests that need longer to switch off.
- **Python 3.13 can skip a `finally`** in a function that also has a `while` loop, when a stop or a timeout lands in that loop. The start of the run warns you. Fixtures and `cleanup:` steps are not affected. Python 3.12 and 3.14 don't have the problem.
- **`pytest.exit()` and `--stepwise` end a sequence without its cleanup steps.** Use `on_fail: stop` or `-x`, which run them.

See also [Order, dependencies and stopping](../build-tests/order-dependencies-and-stopping.md) for stopping by rule, and [Test several units at once](../build-tests/several-units.md).

WAITS: Y238 (decided, not built). `testerkit stop <run>` and a **Stop** button on the website end a run after its cleanup, and replace `kill <pid>` for runs on this page. A stuck cleanup has no time limit: `testerkit stop <run> --now` or **End now** ends it, and the run is aborted. A question asked during cleanup can be answered from the website or another terminal.

OPEN: `kill` on a script that uses `connect()`. Y238 leaves it unsettled.
