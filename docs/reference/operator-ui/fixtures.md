# Fixtures

**URLs:** `/fixtures` (list), `/fixtures/new`, `/fixtures/{id}`, `/fixtures/{id}/edit`

A fixture is the wiring between a UUT's pins and a station's
instrument channels — which probe goes on which pin, which DMM
channel reads which voltage. A fixture lists the parts it can wire
(`parts:`; empty means any part) and the stations it can be used on
(`stations:`; empty means any station). Its connections are keyed by
name, and each names an `instrument_role`. The connection rows carry
free-text UUT-pin and channel fields — they're not validated against
the part's pin map at edit time.

## List — `/fixtures`

A table with one row per fixture that is either configured in the project
(a YAML file exists) or has been observed in run history (no YAML file,
only referenced by past runs). Columns:

| Column | What it shows |
|---|---|
| Status | **Configured** chip (grey) — a YAML file exists. **Observed** chip (amber) — appears in run history but has no YAML file. |
| ID | Fixture identifier |
| Name | Human-readable name |
| Part | Names of the fixture's `parts:`, comma-separated (a part's ID is shown when its name isn't resolvable) |
| Rev | The fixture's `revision` (when set) |
| Connections | Count of the fixture's top-level `connections:` entries; `—` for Observed rows |
| Runs | Total runs that have used this fixture |
| Passed | Run count with outcome `passed` |
| Failed | Run count with outcome `failed` |
| Last Run | Most recent run start timestamp, browser-local time |

Above the table, a filter card with **All / Configured / Observed** buttons
narrows the view. The active filter is mirrored into the URL so the view is
bookmarkable.

A **New Fixture** button at the top right jumps to `/fixtures/new`.
Clicking a Configured row jumps to the detail view at `/fixtures/{id}`.
Observed rows are not clickable — no YAML exists to display.

When no fixtures are configured or observed, the table is replaced with an
empty-state card explaining the entity and offering a Create Fixture button.

## Detail — `/fixtures/{id}`

A header bar (Back + Edit buttons), one Fixture Information card
(Fixture ID, Parts, Stations, Connections count, Description, and one
link per part), then a tab strip with three tabs. Parts and Stations
show the comma-separated `parts:` and `stations:` lists, or `any` when
the list is empty. Each part with a part file links to
`/parts/{part_id}`; a part with no part file shows its ID as plain text.
The Connections count is the number of top-level `connections:`
entries.

| Tab | Content |
|---|---|
| Pin Mappings | The connections table — one row per entry under `connections:`, listed by its key. Columns: Connection (the key), UUT Pin, Net, Instrument (the `instrument_role`), Channel (the `instrument_channel`), Description. Shows "No pin mappings defined." when there are none. |
| Compatible Stations | Lists the required instrument roles, then every station whose instruments include all of them (matched by instrument role name). The fixture's own `stations:` list is not consulted. |
| Diagram | A Mermaid-rendered diagram of the pin-to-instrument wiring, grouped under the fixture's `parts:` (or `UUT` when none are listed). |

## Edit — `/fixtures/{id}/edit`

The Edit page carries the fixture's info fields (Fixture ID, Name,
Parts, Description) plus a **Pin Mappings** card where
you manage connections. Fixture ID is read-only. Parts is a
multi-select dropdown that writes the `parts:` list. A fixture with no
parts shows it empty, and a part listed in `parts:` that has no part
file is shown in the dropdown anyway. The UUT Pin, Net and
Instrument Channel fields on each connection row are **free-text
inputs**, not dropdowns sourced from the part pin map. The Instrument
dropdown on each connection row pulls its options from the union of
all stations' instruments in the project, so any instrument role
declared anywhere is selectable (when no station declares one, the list is `dmm`, `psu`, `eload`, `scope`); an instrument a connection already uses
stays in the list even when no station declares it. Connections are
managed as rows: each row shows its connection name and edits its UUT Pin,
Net, Instrument and Channel fields in place, with a delete button. An Add
Connection dialog creates new rows; it asks for a connection name (required),
UUT Pin, Net, Instrument and Instrument Channel, and the new row is saved
under that name. Changes auto-save.

Not every YAML field is editable here — `instrument_terminal`,
`function`, `route`, `description` on a connection, `stations`,
`uut_resource_name`, `sites`, `revision`, `manufacturer`, `model`,
`serialized` and `base` are YAML-only. Saving a fixture from this page
keeps the fields it does not show, including `stations:`,
`uut_resource_name:` and `sites:`.

## New — `/fixtures/new`

A short form for just the fixture info (Fixture ID, Name, Parts,
Description) — no connection rows. Fixture ID and Name are required;
Parts is an optional multi-select (empty means any part). Create Fixture
redirects to the Edit page, where you add the pin mappings.

## Underlying data

Fixtures are stored as YAML in `fixtures/*.yaml` under the project
root.

For the YAML schema, see
[Configuration reference → Fixtures](../configuration.md#fixture--fixturesidyaml).
For the concept, see [Concepts → Fixtures](../../concepts/configuration/fixtures.md).

## Common tasks

- **Wire a new probe to a pin** — open `/fixtures/{id}/edit`, add a
  connection with a name, UUT pin, instrument role and channel.
- **See where a fixture has been used** — the List view's Runs +
  Passed + Failed columns + Last Run; the [Results list](results/list.md)
  doesn't filter by fixture today, so use the Runs column here as
  the quick scoreboard.

## See also

- [Configuration reference → Fixtures](../configuration.md#fixture--fixturesidyaml)
- [Concepts → Fixtures](../../concepts/configuration/fixtures.md)
