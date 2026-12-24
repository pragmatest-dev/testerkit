# When something goes wrong

Find what you see, do the first thing it says, and follow the link if you need more.

If the bench may still be powered, start with [Stop a run safely](stop-a-run-safely.md#after-an-aborted-run).

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter. Not run again: a damaged or older file, the port in use, the power cut.

## The run didn't start

**`fixture 'dmm' not found`**
The test asks for a role this station doesn't have, or there is no station file. Check the names under `instruments:` in `stations/`. TesterKit gives each role to your tests as a pytest fixture, a value a test gets by naming it ([more in the pytest docs](https://docs.pytest.org/en/stable/how-to/fixtures.html#requesting-fixtures)). See [Stations](../set-up-the-bench/stations.md).

**`driver 'drivers.bench.DMM' could not be loaded: No module named 'drivers'`**
Python doesn't look in your project folder. Add this line to the pytest settings in `pyproject.toml`. If your project has a `pytest.ini`, put `pythonpath = .` there instead: pytest reads only one of the two files.

```toml
[tool.pytest.ini_options]
pythonpath = ["."]
```

**`driver … could not be loaded: module 'drivers.bench' has no attribute 'DMM'`**
The file was found and the class wasn't. Check its spelling in the `driver:` line.

**`instrument at TCPIP::… could not connect`**
Check that it's switched on, then the cable, then the address. No step ran and neither did cleanup, so anything left on earlier is still on.

**`phase 'production': the run does not start`**
The lines below it name every rule the run didn't meet, and the fix: mocks, automatic confirmation, a file that isn't committed, a missing serial number. See [Phases](../fundamentals/phases.md#when-a-run-doesnt-start). To try something quickly, add `--test-phase development`.

**`` `dmm` is a fixture in tests/conftest.py and an instrument in stations/bench_1.yaml ``**
An instrument has one home. Delete the fixture from `conftest.py`. See [Stations](../set-up-the-bench/stations.md).

**It asks for something nobody can answer, or seems to wait forever**
`testerkit dialogs list` shows questions that are waiting. If there are none, another run may be using the same instrument: the second run waits, usually without a message, until the first lets go.

**`error while attempting to bind on address … address already in use`**
`testerkit serve` is already running, or another program has that port. The line "ready to go" above it is wrong. Open the address you already have, or choose another: `testerkit serve --port 8010`.

To find mistakes in your files before a run, use `testerkit validate`.

## The result isn't what I expected

**pytest says PASSED, TesterKit says errored**
A reading given to `verify` came back empty, so there was nothing to judge. Often it's a mock with no value, or a driver method that forgot its `return`. Trust TesterKit. See [When pytest and TesterKit disagree](../fundamentals/outcomes.md#when-pytest-and-testerkit-disagree).

**pytest says FAILED, TesterKit says terminated**
Someone stopped the run. It isn't a verdict on the unit.

**I asked for `production` and the run is saved as `development`**
It was started with `--rehearse` or `--test-phase development`. Both use the production profile without counting. TesterKit never changes the phase by itself. See [Try a production run without it counting](../fundamentals/phases.md#try-a-production-run-without-it-counting).

**It works with mocks and fails on the bench**
A mock answers at once and always the same way. Look first for a missing wait, then for a unit mix-up, such as mV for V.

**It passes on one bench and fails on another**
Compare the two runs: `testerkit show <run_id>` lists the readings and their limits. [Which instrument was used](../set-up-the-bench/serial-numbers-and-calibration.md#see-which-instrument-was-used) is in a report. Then swap the unit, then the meter. See [Compare two runs](../analyze-results/compare-runs.md).

## The run is missing

Work down this list:

1. **Wrong folder.** `testerkit runs` reads the project you are in. The `results →` line at the start of a run says where that run went.
2. **Not in the first page.** The list is cut short. Try `testerkit runs --limit 200`.
3. **Set aside.** `testerkit runs --refused` lists runs TesterKit could not show, and why:

   ```text
   Run ID         UUT Serial   Reason         Detail
   1c5d5c90       BAD          Damaged file   damaged file: Parquet magic bytes not found in footer…
   9ff93ca9-126d  OLD1         Older format   schema version '0.1': unsupported schema version (known: 0.2)
   ```

   The **Results** screen has the same list under **Show runs**. **Try adding again** beside it reads them once more, which helps if a file was in use or out of reach.

   For an older format, see [Upgrade TesterKit](upgrade.md). A damaged file can only come back from a [backup](keep-move-and-clean-up-data.md#back-up).
4. **Sent from Python.** A script that uses `TesterKitClient` saves nothing until it calls `finish()`.
5. **The PC lost power, or everything was killed.** The run comes back when the next run starts in that project. It can drop off the list again while nothing is running, until it has been marked as aborted.
6. **It was killed in its first moments.** Such a run can leave no record at all.

## A run says RUNNING and it isn't

A killed run says `RUNNING` at first and then `aborted`. That takes less than a minute, or 15 minutes and more after a power cut. See [When something goes wrong](../fundamentals/where-your-data-goes.md#when-something-goes-wrong).

If the run came from `TesterKitClient` and all its readings were empty, it says `RUNNING` for good. It is finished. See [Results from LabVIEW, TestStand and scripts](../connect-other-tools/results-from-other-tools.md).

## The screens or lists look wrong

The lists are built from your result files by background services, which the commands call `daemon`. If they look stale or a command hangs, restart the services, then rebuild the lists. Neither touches your results. Don't do it while a run is going.

```bash
testerkit daemon status
testerkit daemon restart --all
testerkit data reindex
```

## Ask for help

Send these, and remove names and serial numbers you can't share:

- `testerkit --version`, your Python version and your operating system
- `testerkit show <run_id> --env`
- `testerkit daemon status`
- The command you typed and everything it printed

WAITS: Y229. Point 6 goes when a run is saved from its first step on.
