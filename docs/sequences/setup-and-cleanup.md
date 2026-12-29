# Setup and cleanup

`setup` and `cleanup` are two lists of steps in a [sequence](sequences.md), before and after its tests. For example, setup switches the supply on, and cleanup switches it off.

Cleanup also runs after a failure, an error or a stop, because the unit and the bench must be left safe. If nothing has to be prepared or switched off, `steps` is enough.

## List order

These are the two lists of the [power board sequence](sequences.md#setup-steps-cleanup). Between them, its `steps` check two rails:

```yaml
# sequences/power_board.yaml (under setup:)
  - name: connect_uut
    prompt: "Connect the board, then press Continue."
  - name: power_on
    action: tests/bench.py::power_on
    params: {vin: 12.0}
```

```yaml
# sequences/power_board.yaml (under cleanup:)
  - name: power_off
    action: tests/bench.py::power_off
```

- `connect_uut` asks the operator to connect the board.
- `power_on` and `power_off` are [actions](actions.md), functions in your project that switch the supply on and off. `vin` is the voltage to set. **On a real bench, `power_on` powers the board.**

**Wire the supply directly to the board, not through a switch.** TesterKit opens a [route](../fixtures/routes.md#supply-through-a-switch) at the end of the step that closed it, so the next step would measure a board without power.

The lists run in this order, wherever they are in the file. Each holds the same [types of step](sequences.md#step-types), and a step has its own outcome and time in all of them.

The saved results name the list in the field `step_section`: `setup`, `main` or `cleanup`. `main` is the `steps` list, with either word in the file. `testerkit show` prints the name in brackets.

If you [run only some steps](step-selection.md), for example with `-k rail_3v3`, setup and cleanup still run.

## Failure by list

Here a stand-in for the multimeter gives no reply, so `rail_3v3` errors:

```text
Step Results:
   0. connect_uut [setup]: done
      observed connect_uut=True
   1. power_on [setup]: done
   2. rail_3v3 [main]: errored
      OSError: simulated VISA timeout
   3. rail_5v [main]: never_ran
      not started: run stopped after `rail_3v3` errored (on_error: stop)
   4. power_off [cleanup]: done
```

With `power_off` as the last entry of `steps`, the same error leaves the supply on. The last line is then:

```text
   4. power_off [main]: never_ran
      not started: run stopped after `rail_3v3` errored (on_error: stop)
```

The list decides what a failed or errored step does to the others:

| Step in | Afterwards |
|---|---|
| `setup` | The rest of `setup` and all of `steps` are left out. `on_error: continue` doesn't change that. |
| `steps` | `on_fail` and `on_error` decide. By default, a failure goes on and an error stops. |
| `cleanup` | The other cleanup steps still run. |

In all three cases, cleanup runs. [Failures and errors](failures-and-errors.md) describes the two settings.

## Cleanup guarantee

Once a step of the sequence has started, every cleanup step runs, except in the cases under [Cleanup limits](#cleanup-limits). It also runs when:

- a setup step failed or errored
- a step stopped the run, or pytest did with `-x`
- somebody pressed Ctrl-C, closed the terminal (Linux and macOS) or stopped the run at a prompt. A test that is running is interrupted first.

Pressing Ctrl-C again doesn't skip cleanup.

A fixture that is still starting when the stop comes, or when a time limit runs out, starts again for the cleanup step that uses it. What it had registered with `request.addfinalizer` by then runs first, once. **Such a fixture's start must work a second time.**

**Write a cleanup step so that it is safe at any point.** `power_off` also runs when `power_on` never did.

A cleanup step can't depend on another one. `requires`, `on_fail: stop` and `on_error: stop` are refused there:

```text
sequences/power_board.yaml: cleanup.power_off.requires: cleanup step 'power_off' requires 'power_on'; every cleanup step runs, whether or not another step did
  Fix: remove `requires:` (and any `{output: ...}`) from the cleanup step; to run steps only together, put them in a sequence of their own and call it
```

(The path is shortened.) If a cleanup step breaks, the run is errored even if all tests passed, and pytest prints a warning:

```text
cleanup step 'power_off' errored
The rig may not be in a safe state: check what these steps were to switch off.
```

A [called sequence](called-sequences.md) has its own lists. Its cleanup runs when the call ends, before the calling sequence goes on.

## Cleanup limits

**Cleanup doesn't run if the program is killed or the PC loses power.** Nothing then switches the supply off: switch it off by hand before you touch the board. Cleanup doesn't replace a hardware interlock.

The same goes for these cases, in which cleanup is skipped too:

- you press `Ctrl-\` on Linux or macOS, which ends the run at once
- a test calls `pytest.exit()`, or pytest's option `--stepwise` ends the run
- the step is [skipped](skips.md), by `skip` in the sequence or a profile, or by a skip in its code

Cleanup has no time limit unless a cleanup step states its own, because a limit could cut off a slow ramp-down. [The limit of a sequence](timeouts.md#sequence-limit) never cuts off a cleanup step.

## Fixtures or lists

A [pytest fixture](https://docs.pytest.org/en/stable/how-to/fixtures.html#teardown-cleanup-aka-fixture-finalization) can also switch something on for a test and off afterwards. By default, that happens for each test: between two steps, the supply is off.

- **Use the lists** for what stays on over several steps, or what should be in the results with its own outcome.
- **Use a fixture** for what one test needs, and for the connection to an instrument, such as `psu`. What a fixture does is not a step in the results.

## Related pages

- [Stop a run](../runs/stop-a-run.md): the ways to stop, and what each one does.
- [Failures and errors](failures-and-errors.md): when a run goes on.
- [A plain pytest test](../get-started/tutorial/plain-test.md): a fixture that switches a supply off.
