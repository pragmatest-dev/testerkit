# Debug a test

At the end of this page, you can run one step alone, stop it at a line, and read an instrument by hand while it is stopped. You need a [test](tests.md) in a [sequence](../sequences/sequences.md).

**The supply stays on while a test is stopped,** and typing `q`, or using `--pdb` with a retry, skips the cleanup steps. Read [Debugger exit](#debugger-exit) before you debug on a real bench.

The outputs are from a copy of the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence), with this sequence and with `bench.py` from [Program the board](program-the-board.md#step-position). They are shortened, also the paths. `rail` checks the 3.3 V rail; `no_load` is a second test from the example, so that there is a step to leave out.

```yaml
# sequences/board_check.yaml
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}

setup:
  - name: power_on
    action: tests/bench.py::power_on

steps:
  - name: rail
    test: tests/test_rail.py::test_rail_within_spec
    timeout_seconds: 2

  - name: no_load
    test: tests/test_rail.py::TestIdle::test_no_load_voltage

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

## Single step

Name the sequence file and the step:

```bash
pytest -v sequences/board_check.yaml::rail
```

```text
sequences/board_check.yaml::power_on PASSED                              [ 33%]
sequences/board_check.yaml::rail PASSED                                  [ 66%]
sequences/board_check.yaml::power_off PASSED                             [100%]
```

`no_load` doesn't run. Setup and cleanup do, and the sequence's limits apply. [Step selection](../sequences/step-selection.md) has more ways to choose.

These options of pytest help too:

| Option | Effect |
|---|---|
| `--lf` | runs only the steps that failed when they last ran; of a step with a [sweep](sweeps.md), the vectors that failed |
| `--maxfail=2` | stops the run after two failures; the cleanup steps still run |
| `--tb=short`, `--tb=line`, `--tb=no` | prints less about each failure |

`--ff`, which runs failed tests first, changes nothing in a sequence, because its steps keep their order.

## Debugger

With [`--pdb`](https://docs.pytest.org/en/stable/how-to/failures.html#using-python-library-pdb-with-pytest), pytest stops where a test fails and opens Python's debugger, before the cleanup steps:

```bash
pytest --pdb sequences/board_check.yaml::rail
```

With `measure_dc_voltage=3.05` for the example's [mock](../stations/mocks.md) multimeter in `conftest.py`:

```text
E   testerkit.execution.verify.LimitFailure: v_rail = 3.05 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
> tests/test_rail.py(22)test_rail_within_spec()
-> verify("v_rail", dmm.measure_dc_voltage())
(Pdb) dmm.measure_dc_voltage()
3.05
```

At `(Pdb)` you can type any Python, with the names the test uses, such as `dmm`.

To stop at a line of your choice, write `breakpoint()` there and run without `--pdb`. `n` then runs the next line ([all commands](https://docs.python.org/3/library/pdb.html#debugger-commands)). Remove `breakpoint()` afterwards: where nobody can type, such as on a build server, it ends the step as errored.

**`--pdb` doesn't work with a [retry](retries.md).** The run ends at the step that has one, with `ERROR: --reruns incompatible with --pdb`, and the cleanup steps don't run: **the supply stays on**. Switch it off yourself. Add `-p no:rerunfailures` to turn retries off.

**The run is saved like any other,** also when you changed something by hand. Don't give it a real unit's serial number.

### Debugger exit

| You type | What happens | Cleanup steps |
|---|---|---|
| `c` | The run goes on, to its next stop or its end | run |
| Ctrl-C, then `c` | The step goes on, later steps don't start | run |
| `q` | The run ends at once | **don't run: the supply stays on** |

After `q`, `testerkit show <run id>` says so:

```text
   3. power_off [cleanup]: never_ran
      not started: the run ended before its cleanup steps ran
```

Then switch the supply off yourself. A pytest fixture's own cleanup, the code after its `yield`, does run.

## VS Code

With the [TesterKit extension](../integrations/vs-code.md) and Microsoft's Python Debugger extension, open the sequence file. **Debug** stands above each step and above the whole sequence.

1. Click beside a line number in the test or driver to set a breakpoint.
2. Click **Debug** above the step.
3. Check the title of the box that opens. If it says REAL and you didn't intend that, press Escape. Otherwise type a made-up serial number, such as `DEBUG`.

While the run is paused, the **Step** view shows the step's inputs, limits and observations. **Stop** ends the step, and the cleanup steps run.

## Timeouts while debugging

A step's [`timeout_seconds`](../sequences/timeouts.md) doesn't end it while a debugger is attached. `rail` has a limit of 2 seconds, and you can stay at its breakpoint for longer.

Other time limits still count, such as the `timeout` of a `subprocess.run` or of your instrument driver.

## Related pages

- [Use the bench from Python](../runs/use-the-bench.md): try an instrument without a test.
- [Stop a run](../runs/stop-a-run.md): what a stop leaves on.
