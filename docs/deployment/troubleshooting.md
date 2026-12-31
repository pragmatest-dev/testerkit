# Troubleshooting

Find the message or the symptom, and do the first thing it says. Look at the instruments first: [an output can stay on](../runs/stop-a-run.md#skipped-cleanup) after a run that was cut off.

Paths in the messages are shortened.

## Refused start

If `pytest` prints a line that starts with `ERROR:` and ends without running a test, there is no run to look up. Most messages have a `Fix:` line.

**`could not be loaded: No module named 'drivers'`**
There is no `drivers` folder in the project folder, the one with `testerkit.yaml`. Move it there, or name its parent folder in [`pythonpath`](../stations/drivers.md#driver-path).

**`could not be loaded: module 'drivers' has no attribute 'DMMM'`**
The class name in the station file is misspelled. Correct `driver`.

**`instrument at TCPIP::192.168.1.102::INSTR could not connect`**
Check that the instrument is on, then the cable, then the [address](../stations/addresses.md). `testerkit station check` tries every instrument.

**`phase 'production': the run does not start:`**
Each line below it is one thing the [phase](../profiles/policies.md) doesn't allow or misses, with its fix. To try something out, add `--test-phase development`. Don't do this for a production unit: its run is saved as `development`.

**`` `dmm` is a fixture in tests/conftest.py and an instrument in stations/bench_01.yaml ``**
Here a fixture is a Python function marked `@pytest.fixture` that gives a test a value. Delete the function `dmm` from `conftest.py`, or give it another name.

**`fixture 'dmm' not found`, or `` argument `dmm` … is not a fixture and gets no value ``**
The station has no [role](../stations/roles.md) called `dmm`. Compare the names under `instruments` in the station file with the test's arguments.

**`is no longer a key here`**
The file is from an earlier version: see [Retired settings](upgrades.md#retired-settings). For other mistakes in a file, see [Validation](../configuration/validation.md#problem-format).

## Unexpected result

**`EmptyReading: verify('v_rail', ...) got no value (None)`**
The driver method returned nothing. Check that it has a `return`. For a mock, add the method to its [mock values](../stations/mocks.md#mock-values).

**pytest says `FAILED`, TesterKit says `errored` or `terminated`**
pytest has one word for all of them. `errored` means something broke, and `terminated` that the run was stopped. [Outcomes](../runs/outcomes.md) explains each.

**The run used mock instruments, or real ones, against your intention**
[Mocks](../stations/mocks.md#whole-bench) lists the settings that turn them on, in their order.

**The run used another bench's station**
Read the `station:` line at the start of the run, which gives the reason. Then [give the bench its computer's name](station-pc.md#station-check).

## Missing run

Check in this order:

1. **The project.** `testerkit runs` lists the runs in the data folder of the project you are in. Projects without `data_dir` share one folder, so their runs are listed together. The line `testerkit: results →` at the start of a run names the [folder](../data/data-directory.md) it was saved in.
2. **The length of the list.** It has the 20 newest runs. Use `testerkit runs --limit 200` or `--uut-serial-number SN001`.
3. **Refused runs.** `testerkit runs --refused` lists runs that TesterKit [can't show](../data/refused-runs.md), with the reason.
4. **A crash or a power cut.** Start `testerkit serve` and wait. If only the run's process ended, the run usually [appears as `aborted`](../data/data-stores.md#crash-behavior) within a minute, also after the computer went off. In rare cases it takes a little over 15 minutes from the run's last event.

## Stuck run

`testerkit run-status 78b14560-abda`, with the run ID from `testerkit runs`, names the step the run is at. These are some of its lines:

```text
status: running
progress_pct: 57
current_step: operator_choice
```

**The run waits for an answer.** `testerkit prompts list`, in the project folder, shows the open question. [Answer it](../runs/answer-a-prompt.md) there or on the operator screen.

**The run waits for an instrument.** Another run or script may be using it. The [wait](../stations/reservation.md#waiting) has no time limit and prints nothing, except in a cleanup step.

**A step doesn't end.** Press Ctrl-C once. If a driver call never returns, [force the end](../runs/stop-a-run.md#forced-end), which can skip cleanup.

**A run that has ended still says `RUNNING`.** It was cut off. [Missing run](#missing-run) says when TesterKit ends it as `aborted`.

## Screens

**`Port 8000 on 127.0.0.1 is in use. Give another port with --port.`**
`testerkit serve` or another program already uses this port. Open `http://localhost:8000` and check on the Launch screen that it lists this project's tests. If it doesn't, start yours with `testerkit serve --port 8010`.

**"Check the runs service", or a list that looks out of date**
The runs service is the [background service](../data/background-services.md) that reads the results. When no test is running, use `testerkit service stop runs` and reload the page. If the list is still wrong, [rebuild the index](../data/manage-data.md#index-rebuild). Neither changes your results.

## Index being built

**`Building the runs index: 500 of 2000 files read`**
The command is waiting, and goes on by itself. See [Index rebuild](../data/manage-data.md#index-rebuild).

**`The runs index is not ready: 500 of 2000 files read.`**
The wait ended before the index was complete. Your data is not affected. Run the command again. If the count does not move, use `testerkit service stop` with the store the message names: the service starts again by itself and goes on.

## Help

Open an [issue](https://github.com/pragmatest-dev/testerkit/issues) with:

- the command and everything it printed
- the output of `testerkit --version` and `testerkit service status`
- your operating system and Python version

Issues are public. Remove serial numbers and names you can't share.

## Related pages

- [Stop a run](../runs/stop-a-run.md): end a run without leaving an output on.
- [Validation](../configuration/validation.md): find mistakes in your files before a run.
- [Background services](../data/background-services.md): the processes behind the lists.
