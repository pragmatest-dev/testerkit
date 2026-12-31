# UUTs

The UUTs screen lists every unit that has been tested with a serial number, with its number of runs. Open it at `/uuts`.

![The UUTs table with the serial number, part number, lot, runs, passed, failed and last run of each unit](../_assets/operator-ui/uuts.png)

## Contents

Each row is one serial number, the unit tested last at the top:

- **Part Number** and **Lot**, when the runs have them
- **Runs**, and how many of them **Passed** and **Failed**
- **Last Run**

A run that ended in another way, such as errored, counts under **Runs** only. A run without a serial number isn't counted on this screen.

## Actions

A click on the heading **Serial**, **Part Number**, **Lot**, **Runs** or **Last Run** sorts all units, not only the page, and starts at page 1. A third click goes back to the unit tested last at the top. The address keeps the order.

The rows don't open anything. To see the runs of one unit, ask for them by serial number:

```bash
testerkit runs --uut-serial-number SN-001
```

The [Results](results.md) screen lists the same runs and opens them, but can't be filtered by unit.

## Empty state

"No UUTs observed yet." means that no saved run has a serial number.

## Related pages

- [Unit identity](../runs/unit-identity.md): the serial number, part number and lot of a run.
- [Failed units](../analysis/failed-units.md): find what a failed unit did differently.
- [Trace a unit](../data/trace-a-unit.md): everything saved about one unit.
