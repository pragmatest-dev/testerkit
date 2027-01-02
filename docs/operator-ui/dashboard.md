# Dashboard

The Dashboard is the first screen of the operator UI. It shows the stations you can start a test on, and how the latest runs ended. Open it at `/`.

![The Dashboard with one station card, Bench 01, and a table of ten recent runs with their outcomes](../_assets/operator-ui/dashboard.png)

## Contents

**Stations** has a card for each [station](../stations/stations.md) file of the project, with its name, description, id and location. A card says nothing about whether the instruments are connected or switched on. To check them, run `testerkit station check <name>`, with the name of the station's file without `.yaml`. It connects every role as a run does, without tests, and reports each one.

**Recent Runs** has the ten latest [runs](../runs/runs.md) that have ended:

- **UUT** is the serial number of the unit. It is empty for a run without one.
- **Outcome** is how the run [ended](../runs/outcomes.md).
- **Phase** is the [phase](../profiles/phases.md) of the run. A [rehearsal](../profiles/rehearsals.md) says so, such as `Rehearsal of production`.
- **Station** is the name of the [station](../stations/stations.md) with its serial number, such as `Bench 01 · BENCH-1`. Without a name it is the name of the station file, and without a station file it is empty.
- **Hostname** is the network name of the computer that ran the test.
- **Started** is in the time zone of your browser.

A run that is still going on is on [Results](results.md). The number at the top right, such as **1 running**, lists it too, also when it was started from a terminal or over MCP. The table doesn't add new runs by itself: reload the page to see them.

## Actions

- **Start Test** on a card opens the [launch form](launch.md) with that station picked. It doesn't start anything yet.
- A click on a run opens its [page](run-page.md).

## Empty state

- With no stations and no runs, a **Getting Started** card shows the commands for a first project.
- With stations but no runs, the table is replaced by "No test runs yet."
- With runs but no station file, the panel says "No stations configured."

A station file with a mistake gives an error card that names the file.

## Related pages

- [Launch](launch.md): the form behind **Start Test**.
- [Results](results.md): all runs.
- [Command line](../reference/cli.md): `testerkit runs` prints the latest runs.
