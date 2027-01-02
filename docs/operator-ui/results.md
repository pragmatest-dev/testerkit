# Results

The Results screen lists the project's runs, newest first. Open it at `/results`. Its title is **Test Results**.

![The Results screen with the counts of runs above a table with outcome, serial number, part number, station, hostname, project, phase, start time, steps, measurements and end time](../_assets/operator-ui/results.png)

## Contents

Each row is a [run](../runs/runs.md): **Outcome**, **Serial**, **Part Number**, **Station** (as on the [Dashboard](dashboard.md)), **Hostname** (the network name of the computer), **Project**, **Phase**, **Started**, **Steps** (a retried step counts once), **Meas** (the number of measurements) and **Ended**. Runs in progress are listed too. A line above groups the sites of a [launch](#launches-with-several-sites). A bell beside the outcome means that the run waits for an answer.

**Total Runs** counts all runs. The other numbers count only the rows on the current page. **Latest** is the start of the newest one. **Pass Rate (page)** is the share of the page's attempts that passed, rounded. An attempt is a run that passed, failed or errored, as in [Metrics](../reference/metric-definitions.md). Terminated runs and those in progress don't count, and a page without an attempt shows **—**. For yield, use [Metrics](metrics.md).

The list updates when a run starts or ends.

### Runs with mocks

**The list does not mark a run with [mocks](../stations/mocks.md).** Mocks take the place of the instruments and return preset values, so a pass made with them looks like a real one here. Runs with mocks are always in the `development` phase, but `development` can also have runs with real instruments. To find out, open the run: its [run page](run-page.md) names the **Mock instruments** the run used, also when a station sets `mock: true` with **Mock instruments** unchecked.

## Launches with several sites

The runs of one [launch](../fixtures/sites.md) with several sites stand together under one line, such as **4 sites, 2 running, 1 passed, 1 failed**. The line folds and opens with its arrow. It starts open while a site runs or when one didn't pass, and folded once all passed. With a filter set it starts open, so that you see the runs it found. A click on the line opens the [run page](run-page.md) with all sites chosen, and a click on a site's row opens it with that site. When the list shows only part of a launch, the line still stands above it. Totals and page lengths count runs, not lines.

## Actions

- A click on a row opens the [run page](run-page.md). The list doesn't show [warnings](../data/events.md#warnings); the run page does.
- **Records per page** changes the length of the list.
- If TesterKit couldn't read or save some runs, a notice is headed with how many are missing from the list and says why. **Show runs** lists them, and **Recover** tries to read or save them again. See [Refused runs](../data/refused-runs.md).

A click on a column heading sorts all runs, not only the page, and starts at page 1. A second click reverses the order, and a third goes back to newest first. Text is ordered as the column shows it, without regard to capitals. Empty cells come last in both directions, so a run that hasn't ended is last under **Ended**. **Steps** doesn't sort. The address keeps the order.

## Filters

The fields above the list narrow it:

- **Project** offers the names of the projects that saved runs recorded; it starts with all of them. Choose one or more. A name matches without regard to capitals, and runs of a project without a name show only under all projects.
- **Serial number** of the unit and **Instrument serial number** match the whole number; `*` stands for any characters (`A-1*`).
- **Instrument role** offers the roles that saved runs recorded, such as `dmm`. With an instrument serial number too, one instrument has to match both. Mocks are left out.
- **Since** and **Until** are the first and last day.

The address keeps the filters. When nothing matches a number without `*`, the screen says how to ask for a part of it.

To filter by part, station, phase or outcome, use the command line. `testerkit show` with a run ID prints one of the runs:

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
