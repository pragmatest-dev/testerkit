# Stop a run

You stop your tests with Ctrl-C in their terminal. Your cleanup code then runs, and the [run](runs.md) is saved with the results so far. TesterKit itself switches no output off: whatever your cleanup doesn't switch off stays on.

**TesterKit is not a safety device.** Your cleanup can't run when the computer freezes or loses power. Interlocks and emergency stops must work without it.

The example is a [sequence](../sequences/sequences.md), a file that lists the steps in order. Its `cleanup` steps [run last, also after an error or a stop](../sequences/setup-and-cleanup.md):

```yaml
# sequences/board_check.yaml
setup:
  - name: power_on
    action: tests/test_board.py::test_power_on
steps:
  - name: soak
    test: tests/test_board.py::test_soak
  - name: final_check
    test: tests/test_board.py::test_final_check
cleanup:
  - name: power_off
    action: tests/test_board.py::test_power_off
```

The `test_` functions are your own code. A `test` judges the unit. An `action` only does something, such as switching the supply on. No real supply was used for the output on this page.

Without a sequence, use a [pytest fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#yield-fixtures-recommended), a function that prepares something a test needs. The code after its `yield` runs when the test ends or is stopped, but not if the stop comes before the `yield`.

In a `unittest.TestCase`, with a sequence or without, a stop also runs `tearDown` and the `addCleanup` functions, but not `tearDown` if the stop comes during `setUp`. A first Ctrl-C during `tearDown` or an `addCleanup` function lets it finish.

## Ctrl-C

Press Ctrl-C once. Here it comes during `soak`, and again during `power_off` (lines left out):

```text
$ pytest -v --uut-serial-number=SN001
sequences/board_check.yaml::power_on PASSED                                                  [ 25%]
sequences/board_check.yaml::soak ^CStop noted: the cleanup steps run once this step ends. Stopping again does not skip it. Ctrl-\ ends the run now and skips the rest of cleanup.
FAILED                                                      [ 50%]
sequences/board_check.yaml::final_check SKIPPED (not started: the run is stopping)           [ 75%]
sequences/board_check.yaml::power_off ^CStop noted: cleanup is finishing; now running step 'power_off'. Stopping again does not skip it. Ctrl-\ ends the run now and skips the rest of cleanup.
PASSED                                                 [100%]
```

The first Ctrl-C interrupts the running test. Further ones don't cut cleanup short, because that could leave an output on. pytest prints `FAILED` for the interrupted test; TesterKit saves it as `terminated`.

If nothing seems to happen, a driver call may have to return first. If it never does, [force the end](#forced-end).

## Bench scripts

A script that uses [`connect()`](bench-sessions.md) has no cleanup steps; its switch-off is in its own `finally`. Ctrl-C, `kill` and, on Linux, a closed terminal interrupt it where it is: the `finally` runs while the instruments are still connected, TesterKit then closes them, and the exit code isn't 0. A second Ctrl-C or `kill` cuts the `finally` short, so a `finally` that hangs can still be ended; a second signal from a closed terminal doesn't. A script that never switches off leaves the output on.

**Closing the terminal doesn't cut a `finally` short** that runs because of Ctrl-C, `kill`, the closed terminal, or an `input()` that found its input ended. **It does cut one reached any other way,** at the normal end of the script or after an error: wait for the script to end. Switch off before the `finally` prints anything: a `print` to a closed terminal raises an error.

**At an interactive prompt** (`python`, `python -i`, IPython), closing the terminal ends Python at once, without any `finally`. Switch off before you close it.

## Skipped cleanup

In these cases an output can stay on, as after a [forced end](#forced-end):

- **`pytest.exit()`, and `--stepwise` at the first failure,** skip the cleanup steps.
- **With `pytest -n`,** which runs tests without a sequence in parallel processes, the cleanup in fixtures and in a `unittest.TestCase` is cut off 10 seconds after a stop.
- **On Windows, a stop with several [sites](../fixtures/sites.md)** ends them without cleanup.
- **On Python 3.13,** a stop can skip a `finally` or the end of a `with` block in a function with a `while` loop. Use a cleanup step or fixture.

## Closed terminal

On Linux, closing the terminal does the same as Ctrl-C, because an output could otherwise stay on unattended. On macOS and Windows this is untested: press Ctrl-C and wait for the end first.

**Over ssh,** a lost connection ends the run only once the ssh server notices it. Set [`ClientAliveInterval`](https://man.openbsd.org/sshd_config#ClientAliveInterval) on that server, or start long runs from the [operator UI](../operator-ui/launch.md) or in [`tmux`](https://github.com/tmux/tmux/wiki), a terminal that stays open on the server. Leaving `tmux` with its detach command doesn't stop the run.

**A run started with `nohup` goes on** when its terminal closes. Stop it [by its process](#stopped-server).

## Stopped server

A run started in the browser belongs to the TesterKit server, the `testerkit serve` command. Closing the browser tab doesn't stop the run. The only button that does is **Stop run** in a [question the run asks](answer-a-prompt.md).

Ctrl-C in the server's terminal stops all runs it started. It waits for their cleanup, and names each run and one of its steps:

```text
testerkit: waiting for cleanup to finish: 52df3ce2-5f46-43e6-9a48-83f4c9ad6df3 (power_on). Stopping again does not skip it. Ctrl-\ ends them now and skips the rest of it.
```

To stop only one, on Linux, find its process by the unit's serial number.

```bash
pgrep -af uut-serial=SN003
```

Then `kill` the process number of the line that runs pytest, without `-9`. Cleanup runs. Stop the whole server on other systems, or if the serial number was typed in after the start: it isn't in the process list then.

## Forced end

Cleanup has no time limit unless you set `timeout_seconds` on a cleanup step, because a limit could cut off a slow ramp-down. If a step or cleanup hangs, press **Ctrl-\\** on Linux or macOS. The run ends at once, without the rest of cleanup. **During a step, this skips every cleanup step.** Here it comes during `power_off`:

```text
sequences/board_check.yaml::power_off ^\Ending the run now: the rest of cleanup was skipped.
```

Then switch the outputs off at the instruments. Windows has no such key: end the Python process there, which runs no cleanup.

A cleanup step can also wait for an instrument that another run uses. It then says which run has it, and the output stays on until that run lets go. To prevent this, [reserve the instrument](../stations/reservation.md#sequence-reservation) for the whole sequence.

## After a stop

| What happened | Your cleanup | Output afterwards | [Outcome](outcomes.md) |
|---|---|---|---|
| Ctrl-C, closed terminal, stopped server, `kill` without `-9`, [Stop run at a prompt](answer-a-prompt.md), `q` at [the debugger](../tests/debug-a-test.md#debugger-exit) in a sequence | Runs | Off if your cleanup switched it off | `terminated` |
| Ctrl-\\, `pytest.exit()`, `--stepwise` | Cut off or skipped | Can be on | `aborted` |
| `kill -9`, process ended in the Windows Task Manager | Doesn't run | Can be on | `aborted` |

Except in the last case, TesterKit also calls `disconnect()` or `close()` on the drivers it connected. An output stays on unless your driver switches it off.

`testerkit runs` lists the run IDs (lines left out below):

```text
$ testerkit show ef75dc24-38d5
  Outcome: terminated
   0. power_on [setup]: done
   1. soak [main]: terminated
      KeyboardInterrupt
   2. final_check [main]: never_ran
      not started: stopped with Ctrl-C
   3. power_off [cleanup]: done
```

`done` means that `power_off` ran without an error. To know that the output is off, read it back in that step or look at the instrument.

After `kill -9`, the run normally reads `RUNNING` for up to a minute.

## Related pages

- [Setup and cleanup](../sequences/setup-and-cleanup.md): write the steps that switch the bench off.
