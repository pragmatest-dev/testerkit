# Sessions

A session is the period from when a program starts using TesterKit until it finishes, such as one start of `pytest`. TesterKit gives each session an ID, and what it saves during the session carries that ID.

pytest uses the word "session" too, for one execution of pytest. A TesterKit session can contain several of those, as in the example below.

A [run](../runs/runs.md) is the results of testing one unit under test (UUT) once. A session groups the runs that one start of `pytest` made. For work at the bench without a run, it groups what was recorded.

## Example session

The [`12-parallel-sites` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/12-parallel-sites) tests two units at the same time. The tree shows one session of the example, started with `--uut-serial-numbers left=SN-A,right=SN-B` on the command line instead of in `pytest.ini`:

```text
Session 012b0c2e
├── Run 0d1bbca5: site left, unit SN-A, passed
└── Run 623f2f41: site right, unit SN-B, passed
```

The tree shows only the start of each ID. TesterKit creates the IDs.

The session began when `pytest` started and ended after both runs had ended. Its first event, an entry in TesterKit's [record of what happened](events.md), says which program started it, on which computer, and at which [station](../stations/stations.md), the test bench.

## Sessions and runs

| What you do | Sessions | Runs |
|---|---|---|
| start `pytest` to test one unit | 1 | 1 |
| start `pytest` again for the same unit | 1 more | 1 more |
| start `pytest` to test two units at the same time | 1 | 2, one for each unit |
| connect to a station from a script or a notebook | 1 | 0 |

A session does not hold the history of a unit. To find all its runs, [look for its serial number](trace-a-unit.md). A [retry](../tests/retries.md) of a step stays in the same run and session.

A script or a notebook connects with `testerkit.connect`, the Python function that gives it the instruments of a station. The session ends when that connection is closed: see [Bench sessions](../runs/bench-sessions.md).

A start of `pytest` can also give a session without a run: when no test is selected, or when a policy of the [phase](../profiles/phases.md), the stage of testing the product is in, refuses the start, for example because the instruments are [mocks](../stations/mocks.md), objects that take the place of drivers.

The plugin [pytest-xdist](https://pytest-xdist.readthedocs.io/en/stable/), which spreads tests over several processes, is another exception. Used from the command line, it gives each process that runs tests a session and a run of its own, and the `pytest` you started has a session without a run.

## Sessions and sites

A [site](../fixtures/sites.md) is a position for one unit on the test fixture, the hardware that connects the units to the instruments. The example has the sites `left` and `right`. Each site runs pytest in a process of its own, and these processes share the TesterKit session. A [pytest fixture with `scope="session"`](https://docs.pytest.org/en/stable/how-to/fixtures.html#scope-sharing-fixtures-across-classes-modules-packages-or-session), a function whose result is kept until pytest ends, is therefore set up separately at each site.

Each run has its own [outcome](../runs/outcomes.md): if SN-A fails, the run of SN-B can still pass. The session has no outcome.

The [run page](../operator-ui/run-page.md), the screen that shows one run, uses the session to list the other sites with their serial numbers and outcomes.

## Session data

With the session ID you can [read the events](read-events.md) of all its runs together. A run gives you its session ID when you [read it from Python](../analysis/query-from-python.md). It is saved with:

- **Runs,** beside the run ID.
- **Events.** The events of a run and its steps, such as the start of a step, have the run ID too. Others, such as the start and end of the session, have only the session ID.
- **[Channel data](channels.md),** a signal recorded over time. In the example, the sites share a multimeter, and the readings of each site are saved with the session ID and the name of the site.
- **[Attached files](files.md),** such as a photo of the board. A file saved with `testerkit.files` during a test has the run ID too. For one saved with `observe`, the run holds the link.

## Related pages

- [Data model](data-model.md): how a run is organised.
- [Bench sessions](../runs/bench-sessions.md): use the instruments from a script or a notebook.
