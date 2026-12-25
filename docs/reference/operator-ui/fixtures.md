# Fixtures

**URLs:** `/fixtures` (list), `/fixtures/{id}`

A fixture is the wiring between a UUT's pins and a station's
instrument channels — which probe goes on which pin, which DMM
channel reads which voltage. A fixture lists the parts it can wire
(`parts:`; empty means any part) and the stations it can be used on
(`stations:`; empty means any station). Its connections are keyed by
name, and each names an `instrument_role`. The pages do not create or edit
fixtures: author the YAML.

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

Clicking a Configured row jumps to the detail view at `/fixtures/{id}`.
Observed rows are not clickable — no YAML exists to display.

When no fixtures are configured or observed, the table is replaced with an
empty-state card: add `fixtures/<id>.yaml`, or, for a fixture with a controller
or built-in instruments, run
[`testerkit fixture setup <id>`](../cli.md#testerkit-fixture-setup).

## Detail — `/fixtures/{id}`

One Fixture Information card (a Back button, Fixture ID, Parts, Stations,
Connections count, File to edit, Description, and one link per part), then a
tab strip with three tabs. File to edit is the fixture's YAML file, relative
to the project. Parts and Stations
show the comma-separated `parts:` and `stations:` lists, or `any` when
the list is empty. Each part with a part file links to
`/parts/{part_id}`; a part with no part file shows its ID as plain text.
The Connections count is the number of top-level `connections:`
entries.

| Tab | Content |
|---|---|
| Pin Mappings | The connections table — one row per entry under `connections:`, listed by its key. Columns: Connection (the key), UUT Pin, Net, Instrument (the `instrument_role`), Channel (the `instrument_channel`), Description. Shows "No pin mappings defined." when there are none. |
| Compatible Stations | Lists the required instrument roles, then every station whose instruments include all of them (matched by instrument role name). The fixture's own `stations:` list is not consulted. A station file that fails to load is named in one line above the stations that did load. |
| Diagram | A Mermaid-rendered diagram of the pin-to-instrument wiring, grouped under the fixture's `parts:` (or `UUT` when none are listed). |

## Underlying data

Fixtures are stored as YAML in `fixtures/*.yaml` under the project
root.

For the YAML schema, see
[Configuration reference → Fixtures](../configuration.md#fixture--fixturesidyaml).
For the concept, see [Concepts → Fixtures](../../concepts/configuration/fixtures.md).

## Common tasks

- **Wire a new probe to a pin** — add an entry under `connections:` in the
  file the detail page names, with a UUT pin, instrument role and channel.
- **See where a fixture has been used** — the List view's Runs +
  Passed + Failed columns + Last Run; the [Results list](results/list.md)
  doesn't filter by fixture today, so use the Runs column here as
  the quick scoreboard.

## See also

- [Configuration reference → Fixtures](../configuration.md#fixture--fixturesidyaml)
- [Concepts → Fixtures](../../concepts/configuration/fixtures.md)
