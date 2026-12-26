# System designer

The System Designer is an experimental screen for drawing the wiring between a part's pins and a station's instruments, and it saves nothing. Open it at `/designer`.

![The pins TP_VIN and TP_VOUT wired to the power supply and the multimeter, and TP_GND not wired](../_assets/operator-ui/designer.png)

## Contents

- **Design Surface:** the part's pins on the left, the instrument channels on the right, and a line for each connection
- **pins wired** and **available:** how many pins are wired, and how many are left
- **Connections:** the wiring as a table
- **YAML Preview:** the wiring as a fixture file

**The wiring in the picture isn't complete:** `TP_GND` and the LO terminals have no connection, so the unit has no return path.

A channel that the instrument's definition calls `1` is drawn as CH1. The fixture file uses `1`.

## Actions

- Choose a **Part** and a **Station**, or click **Load Fixture** to start from an existing fixture.
- Click a pin, then a terminal of a channel, such as HI or LO, to wire them. Any pin can go to any terminal, so check the result yourself.
- Click a line, then **Delete Connection**, to remove it.
- Click **Auto-Match** to fill in connections for the pins that have none, or **Clear All** to remove every connection.
- Click **Add Instrument** to try an instrument the station doesn't have. The station file isn't changed.

To keep the wiring, copy it from **YAML Preview** into a file in `fixtures/`, and [check the fixture](../fixtures/wire-a-fixture.md) before you connect a unit.

The part, station and fixture are kept in the address, for example `/designer?part=buck_3v3&station=bench_01`. The wiring isn't, so reloading the screen loses it.

## Empty state

"Select a part and load a station to begin" shows when the project has no station and no part is chosen.

## Related pages

- [Matching](../stations/matching.md): whether a station's instruments can test a part.
- [Fixtures](fixtures.md): the wiring that is saved in the project.
