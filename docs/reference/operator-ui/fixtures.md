# Fixtures

**URLs:** `/fixtures` (list), `/fixtures/{id}`, `/fixtures/{id}/edit`

A fixture is the wiring between a UUT's pins and a station's
instrument channels — which probe goes on which pin, which DMM
channel reads which voltage. A fixture lists the parts it can wire
(`parts:`; empty means any part) and the stations it can be used on
(`stations:`; empty means any station). Its connections are keyed by
name, and each names an `instrument_role`.

## List — `/fixtures`

**New** opens an unsaved fixture in the [editor](#editor--fixturesidedit).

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
empty-state card: press New, or add `fixtures/<id>.yaml`, or, for a fixture with a controller
or built-in instruments, run
[`testerkit fixture setup <id>`](../cli.md#testerkit-fixture-setup).

## Detail — `/fixtures/{id}`

One Fixture Information card (an **Edit** button, a Back button, Fixture ID, Parts, Stations,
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

## Editor — `/fixtures/{id}/edit`

The editor changes a fixture file. The bar above has the fixture dropdown, **Settings**,
**New**, undo, redo and Save. No instrument is contacted from this page.

The part's pins are on the left, the instrument channels and terminals on the right, and
each connection is a wire between them. The pins are those of the parts in `parts:`, or of
the project's only part when the list is empty. The instruments are those of the first
station in `stations:` (the project's default station when the list is empty) and the
fixture's own.

### Wiring

Pick a pin, then a terminal, with the mouse, a tap or the keyboard. Terminals that serve
the pin's specs show **+**; the others are dimmed, say why on hover, and can still be
wired. Whether a channel serves a spec is what a station match decides: the function, the
direction, and the ranges the spec states under `signals:`.

A new wire is named after the spec it serves, or after the pin. A pin's second wire needs
its own function, so both get one. A terminal that is already reached through a switch is
wired through the same switch, on its next free channel.

A warning under the drawing names the pins that have specs and no wire, and two pins
wired to one terminal with nothing to switch between them. `testerkit validate` accepts
both.

Pick a wire to change it:

| Tab | What you do there |
|---|---|
| Wire | The pin, what the wire is used for (its function), the instrument, channel and terminal. |
| Switch | What the wire goes through: the switch, the channels to close, and how long to wait. |
| Used by | The specs measured through the wire and the steps that use it. |
| YAML | The file as it will be saved. |

The wire's name is the title of the panel. **+ Wire** adds another from the same pin. A
wire cannot be renamed or deleted while a sequence, profile or sidecar names it, or while
a fixture that builds on this one would stop loading.

### Sites

**Settings** → **Boards at once** adds, names and removes sites; a fixture has none or at
least two. Each site is a tab above the drawing. There, pick a wire and then a terminal,
or change a field in the panel: only what differs from the shared wire is saved for the
site, and **↺ shared** takes it back. Wires are added, renamed and deleted under
**All sites**. A site that a fixture asset names cannot be renamed or removed.

### Settings

What the fixture builds on, its name, description, unit address, maker, model and
revision, the parts and stations it lists, whether each copy has a serial number, its
sites, and the file name. A part or station is refused when the fixture's wires do not
fit it. The fixture's `driver`, `resource_name` and `instruments`, a wire's `net` and
`description`, and a site's `uut_resource_name` and `description` are edited in the file.

### Saving

As in the [station editor](stations.md#saving).

## Underlying data

Fixtures are stored as YAML in `fixtures/*.yaml` under the project
root.

For the YAML schema, see
[Configuration reference → Fixtures](../configuration.md#fixture--fixturesidyaml).
For the concept, see [Concepts → Fixtures](../../concepts/configuration/fixtures.md).

## Common tasks

- **Wire a new probe to a pin** — press **Edit**, pick the pin, then the terminal.
- **See where a fixture has been used** — the List view's Runs +
  Passed + Failed columns + Last Run; the [Results list](results/list.md)
  doesn't filter by fixture today, so use the Runs column here as
  the quick scoreboard.

## See also

- [Configuration reference → Fixtures](../configuration.md#fixture--fixturesidyaml)
- [Concepts → Fixtures](../../concepts/configuration/fixtures.md)
