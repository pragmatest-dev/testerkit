# Fixtures

The Fixtures screen shows how each fixture connects the unit's pins to the station's instruments. Open it at `/fixtures`.

![The Pin Mappings tab: TP_VIN goes to channel CH1 of psu, TP_VOUT to channel 1 of dmm](../_assets/operator-ui/fixtures.png)

## Contents

The list has one row for each fixture, with its part, number of **Connections**, runs and last run. [**Status**](tour.md#file-status) says whether it has a file in `fixtures/`.

A fixture's own page names the parts and stations it is for, with **any** when the file names none, and its [sites](../fixtures/sites.md) when it has several. It has these tabs:

- **Pin Mappings:** for each connection, its site when there are several, its name in the file, the unit's pin and net, the instrument's role and channel, and its description. It doesn't show the terminal, such as `hi`.
- **Compatible Stations:** the roles the fixture needs, and the stations that have them.
- **Diagram:** the same connections as a drawing.
- **Versions:** every [version](versions.md) of the fixture file.

## Actions

- Click a fixture to open its page. An observed one shows its [versions](versions.md).
- Click the part's name to open the part, or **View Station** to open a station.

- Click **New** on the list, or **Edit** on a fixture's page, to open the [fixture editor](fixture-editor.md).

**File to edit** names its file.

## Filters

**All**, **Configured** and **Observed** choose the rows.

## Empty state

"No fixtures configured or observed" comes with the ways to add one: a file in `fixtures/`, or `testerkit fixture setup <id>` for a fixture with instruments of its own or a controller, a device that runs the fixture.

## Related pages

- [Fixtures](../fixtures/fixtures.md): what a fixture file says.
- [Connections](../fixtures/connections.md): one line of the wiring.
- `testerkit fixture show <fixture>` prints one fixture.
