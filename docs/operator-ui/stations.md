# Stations

The Stations screen shows each bench: its instruments, what they can do, and the runs made there. Open it at `/stations`.

![The Recent Runs tab of a station, with the unit, project, start time and outcome of each run](../_assets/operator-ui/stations.png)

## Contents

The list has one row for each station, with the number of **Instruments**, the **Runs**, how many **Passed** and **Failed**, and the **Last Run**. [**Status**](tour.md#file-status) says whether it has a file in `stations/`.

A station's own page has these tabs:

- **Instruments:** each role with its driver, definition, resource name and the serial number the station file asks for (**Pinned serial number**). **Status** is **Mocked** for a role with `mock: true` in the station file, and empty for every other role. The page doesn't check that an instrument answers. To check the station, run `testerkit station check <name>`, with the name of its file without `.yaml`: it connects every role as a run does, without tests, and reports each one.
- **Capabilities:** what the instruments can measure or source, from their definitions.
- **Recent Runs:** up to 20 runs on this station, taken from the project's newest 100 runs, each with its unit, outcome, phase, project and start time.
- **Versions:** every [version](versions.md) of the station file.

## Actions

- Click a station to open its page. An observed one shows its [versions](versions.md).
- Click a recent run to open its [run page](run-page.md).
- Click **Start Test** to open the [Launch](launch.md) screen with this station chosen. Nothing runs until you start it there.

- Click **New** on the list, or **Edit** on a station's page, to open the [station editor](station-editor.md).

**File to edit** names its file.

## Filters

**All**, **Configured** and **Observed** choose the rows.

## Empty state

"No stations configured or observed." comes with the ways to add one: `testerkit station setup`, or a file in `stations/`.

## Related pages

- [Stations](../stations/stations.md): what a station file says.
- `testerkit station show <station>` prints one station.
