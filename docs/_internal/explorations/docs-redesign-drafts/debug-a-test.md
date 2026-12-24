# Debug a test

A reading is wrong and you want to know why. Python's debugger stops the test with the board on and lets you type: read the meter again, change the supply, look at a value.

> **The board stays powered while the test is stopped.** How you leave the debugger decides whether it's switched off at all, so read [Leave it safely](#leave-it-safely) first.

With no test written yet, [use the bench from Python](../run-and-operate/interactive-sessions.md) instead.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

## Stop at a line

Write `breakpoint()` where you want to stop, and start the test in a terminal:

```python
# tests/test_rail.py
def test_rail(powered, dmm, verify):
    breakpoint()
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

`powered` is the pytest fixture that [turns the board on and off](write-a-test.md#turn-the-board-off-whatever-happens).

```text
> tests/test_rail.py(2)test_rail()
-> breakpoint()
(Pdb) dmm.measure_dc_voltage()
3.05
(Pdb) powered.set_voltage(5.5)
(Pdb) dmm.measure_dc_voltage()
3.31
(Pdb) c
```

At `(Pdb)` you can type any Python, with the names the test asked for. These commands move you on ([all of them](https://docs.python.org/3/library/pdb.html#debugger-commands)):

| Type | To |
|---|---|
| `n` | Run the next line |
| `c` | Go on to the end, or to the next `breakpoint()` |
| `u` | Go up to the function that called this one |

## Stop where it fails

With [`--pdb`](https://docs.pytest.org/en/stable/how-to/failures.html#dropping-to-pdb-on-failures), pytest stops at the failure, before anything is switched off:

```bash
pytest --pdb --tb=short tests/test_rail.py
```

```text
E   testerkit.execution.verify.LimitFailure: v_rail = 3.05 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
> tests/test_rail.py(3)test_rail()
-> verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
(Pdb) dmm.measure_dc_voltage()
3.05
```

It stops at the line of your test that failed.

> **Don't use `--pdb` when a step has a [retry](retries.md).** The run ends when it reaches that step, with `ERROR: --reruns incompatible with --pdb`. In a sequence, the supply stays on. Add `-p no:rerunfailures` to switch retries off for this run, or use `breakpoint()`.

## Leave it safely

| Type | What happens | In a sequence, do `cleanup` steps run? |
|---|---|---|
| `c` | The run goes on | Yes, at the end |
| Ctrl-C, then `c` | The rest doesn't start | Yes |
| `q` | The run ends at once | **No. The supply stays on** |

This is the end of a sequence left with `q`:

```text
Step Results:
   0. power_on [setup]: done
   1. rail [steps]: failed (1 measurements)
   2. led [steps]: never_ran
      not started: the run ended before its cleanup steps ran
   3. power_off [cleanup]: never_ran
      not started: the run ended before its cleanup steps ran
```

A pytest fixture such as `powered` does switch off after `q`. After Ctrl-C the debugger may open once more; type `c` again. If you typed `q`, [treat the bench as live](../run-and-operate/stop-a-run-safely.md#after-an-aborted-run).

## Run one step again

```bash
pytest sequences/board_check.yaml::rail
```

Setup and cleanup run too, so the board is powered. `pytest --lf` runs [what failed last time](https://docs.pytest.org/en/stable/how-to/cache.html#rerunning-only-failures-or-failures-first).

## What gets saved

The run is saved like any other, and a test you helped along can read **passed**. Nothing says that you changed the voltage. So don't give the unit's real serial number while you debug.

- **After `q`,** the run is aborted in a sequence and terminated in plain pytest. After Ctrl-C it's terminated.
- **A `verify` you type at a `breakpoint()`** is saved with that test. At a `--pdb` stop it's saved as a step of its own, so don't type it there.
- **What you ask an instrument** is on the **Channels** screen, with the test's own readings.

## Good to know

- **A step's time limit keeps running at a `breakpoint()`.** When [`timeout_seconds`](order-dependencies-and-stopping.md#end-a-step-that-hangs) is over, the step ends under your hands and cleanup runs. Raise it while you debug. At a `--pdb` stop the clock is already off.
- **Take `breakpoint()` out again.** Where nobody can type, such as on a build server, it acts like `q`.
- **The instruments stay yours.** Another run on this bench waits until you're done.

OPEN: `q`, and `--pdb` with a retry, end a sequence with the supply on. Ctrl-C doesn't. Nothing in the decision log says whether that is intended.
