# Runs

A run is the results of testing one unit once: every reading, with its limit if it has one, whether the unit passed, and when it was tested. When you start your tests with `pytest`, TesterKit normally makes one run, fills it in as the tests report, and saves it.

pytest reports whether a test passed, but doesn't save what it measured. The run keeps the readings. A test that raises an error also leaves a run, so the readings taken before the error aren't lost.

This starts one test for the unit with serial number SN001 and shows part of its run:

```text
$ pytest tests/test_rail.py::test_rail_within_spec --uut-serial-number=SN001
...
============================== 1 passed in 0.08s ===============================

$ testerkit show 06e395a9-0988
Test Run: 06e395a9-0988-4ea1-81c7-19f3540cc2f0
  UUT Serial: SN001
  Outcome: passed
  Started: 2026-12-25T17:30:28-0700
  Ended:   2026-12-25T17:30:28-0700

Step Results:
   0. test_rail_within_spec: passed (1 measurements)

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

The test is from the [`02-verify` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify), which uses [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. The unit under test (UUT) is the board it checks. Each test is a [step](../sequences/steps.md), and `v_rail` is the name of the [reading](../tests/measurements.md).

To try an instrument from a script, use a [bench session](bench-sessions.md).

## Units and runs

Testing a unit again makes a new run. Without a serial number there is still a run, but [nothing says which unit it was](unit-identity.md).

- **A repeated test stays in its run.** When a [retry](../tests/retries.md) repeats a test, the run contains every attempt.
- **Several units make several runs.** Units tested side by side, each in its own [site](../fixtures/sites.md), or position, get a run each, together in one [session](../data/sessions.md).
- **Parallel processes each save a run.** With the `-n` option of the pytest-xdist plugin, one unit's results are spread over several runs.

## Run start

TesterKit first checks your settings and asks for what is missing. From the [station](../stations/stations.md), the file that lists a bench's instruments, it connects those that a selected test or one of its fixtures takes as an argument, or that a sequence step names.

The run then starts with the first step or [pytest fixture](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are), a function that prepares something a test needs. From then on there is a run. If you connect the power supply in a fixture of your own and it doesn't answer, the run is saved as `errored`.

When no test is selected, or every test is marked with pytest's `skip`, there is no run. If a sequence or profile skips them all with `skip:`, the run is saved as `skipped`.

## Refused start

A start that ends before the first step or fixture isn't a run. The terminal shows the reason.

This is the same test in the `production` [phase](../profiles/phases.md), a stage of testing added to the example's `testerkit.yaml`. `addopts` is pytest's setting for default options:

```text
ERROR: phase 'production': the run does not start:
  - policy 'require_real_hardware' (built in): mock instruments are on (--mock-instruments, on the command line or in addopts). Fix: turn them off for this run, or set `require_real_hardware: false` under phases.production in testerkit.yaml
```

Other causes are:

- a misspelled key in `testerkit.yaml`
- an unmet [policy](../profiles/policies.md), what a phase requires of a run, such as test files committed to git
- an instrument that doesn't answer when TesterKit connects it before the run
- a test file that Python can't import

## Run end

A run ends after its last test and the cleanup that follows. It then gets one [outcome](outcomes.md): the most severe of its steps (each step's last attempt), or of what ended the run early.

**A run can end early.** It stops and cleans up when you press Ctrl-C or, on Linux, close its terminal: an output could otherwise stay on with nobody there. [Stop a run](stop-a-run.md) has the details and exceptions.

**A run whose process is killed gets no cleanup.** TesterKit finds that the process is gone and saves the run as `aborted`. The run, its steps and every `failed` or `errored` reading are on disk as soon as they happen, so they are kept. Other readings from about the last second can be missing. [Data stores](../data/data-stores.md) covers a crash of the computer.

## Run record

`testerkit runs` lists the most recent runs, with `RUNNING` for one that hasn't ended. A finished run is a Parquet file [in the data folder](../data/data-directory.md).

It holds the steps, their readings and limits, and [the conditions they were taken under](../data/data-model.md). It also names the unit, the phase, the station if you use one, the Python and TesterKit versions, and the git commit of your tests, if any.

**Every run has its own ID.** You can shorten it to any unique start.

## Related pages

- [Run lifecycle](run-lifecycle.md): from the command to the saved result.
- [Trace a unit](../data/trace-a-unit.md): find all runs of one unit.
- [Outcomes](outcomes.md): what `passed`, `failed` and `errored` mean.
