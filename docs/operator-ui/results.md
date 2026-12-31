# Results

The Results screen lists the project's runs, newest first. Open it at `/results`. Its title is **Test Results**.

![The Results screen with the counts of runs above a table with outcome, serial number, part number, hostname, project, phase, start time, steps, measurements and end time](../_assets/operator-ui/results.png)

## Contents

Each row is a [run](../runs/runs.md): **Outcome**, **Serial**, **Part Number**, **Station** (as on the [Dashboard](dashboard.md)), **Hostname** (the network name of the computer), **Project**, **Phase**, **Started**, **Steps** (a retried step counts once), **Meas** (the number of measurements) and **Ended**. Runs in progress are listed too. A bell beside the outcome means that the run waits for an answer.

**Total Runs** counts all runs. The other numbers count only the rows on the current page. **Latest** is the start of the newest one. **Pass Rate (page)** is the share of those rows that passed. Every other run lowers it, also terminated ones and those in progress. For yield, use [Metrics](metrics.md).

The list updates when a run starts or ends.

### Runs with mocks

**No screen marks a run with [mocks](../stations/mocks.md).** Mocks take the place of the instruments and return preset values. A pass made with **Mock Hardware** checked looks like a real one here. Runs with mocks are always in the `development` phase, but `development` can also have runs with real instruments. To find out, open the run and its [Configuration tab](run-page.md#configuration-tab): **Command line** lists `--mock-instruments` for a run launched with the box checked.

## Actions

- A click on a row opens the [run page](run-page.md). The list doesn't show [warnings](../data/events.md#warnings); the run page does.
- **Records per page** changes the length of the list.
- If TesterKit couldn't read some saved runs, a notice says why. **Show runs** lists them, and **Try adding again** repeats the attempt. See [Refused runs](../data/refused-runs.md).

The list has no filters, and the arrows in the column headings don't sort it. To find runs by unit, part, station, phase, outcome or date, use the command line. `testerkit show` with a run ID prints one of them:

```bash
testerkit runs --uut-serial-number SN-001 --outcome failed
testerkit show 7d4b48b3-8ea4
```

## Empty state

"No test results found.", with a button **Launch a Test**. If there are only runs that couldn't be read, it says "No runs in the current data format."

## Related pages

- [Find a run](../analysis/find-a-run.md): every way to search.
- [UUTs](uuts.md): the same runs, by unit.
- [Outcomes](../runs/outcomes.md): what each outcome means.
