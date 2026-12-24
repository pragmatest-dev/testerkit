# System Designer

**URL:** `/designer`

The System Designer is the visual surface for wiring a part's
UUT pins to a station's instrument channels. Pick a part, pick
a station, click a pin, click an instrument channel — the page
draws the wire and shows the fixture YAML for it.

**Nothing on this page is saved**, and the page says so. To keep a wiring,
copy the connections from the YAML Preview tab into a fixture file under
`fixtures/`. Reloading the page drops changes you made on it.

The bottom of the page has two tabs (Connections, YAML Preview) that
always reflect the current graph state.

> **Experimental.** The System Designer is less mature than the rest
> of TesterKit, and the screen carries an "Experimental" banner. Expect
> rough edges, and check the YAML you copy before you depend on it
> in a run.

## Top bar — selection

| Control | Purpose |
|---|---|
| Part | Dropdown of every part in the project's `parts/` directory. Picking one loads the part's pin map onto the design surface and, if a matching fixture YAML already exists for the auto-generated fixture ID, loads its connections too. |
| Station | Dropdown of every station in the project's `stations/` directory. Picking one loads the station's instruments + channels into the right-side pool of wiring targets. Each role's channels come from the instrument definition its `definition:` names (a single channel `1` when the role names none or the definition lists no channels). A role that leaves out `type` shows the `type` of its definition. |
| Load Fixture | Opens a dialog listing every fixture in `fixtures/`. Pick one and the designer replaces the current connections with that fixture's. |
| Add Instrument | Opens a dialog to add an instrument to this designer view only; the dialog says so, and the station file is not changed. Fields: Instrument Type (optional dropdown with one entry per `type` found among the project's own instrument definitions in `instruments/`, the shipped `generic_*` templates excluded unless you copied them in; selecting one pre-fills the channel names from that definition's channels and carries its capabilities), Role Name (e.g. `dmm`, `psu`), Driver (e.g. `examples.drivers.DMM`), Channels (comma-separated). The instrument is gone when the page reloads. |

## ID bar

| Field | Purpose |
|---|---|
| System ID | A label for the design, filled with `<part_id>_system` when a part is picked and the field is empty. It is not written to any file. |
| Fixture ID | The fixture the design is for, filled with `<part_id>_fixture_v1` when a part is picked and the field is empty, or with the loaded fixture's ID. It is kept in the URL as `fixture=`. |

## Status bar

A row of counters and toggles, just above the design surface:

| Indicator | Meaning |
|---|---|
| `N / M pins wired` | How many of the part's pins are connected, and the total. |
| `N available` | How many pins are still unconnected. |
| `N instruments` | Instruments currently in the station. |
| Wiring: \<pin\> | When a pin is selected and waiting for a channel click, the status bar shows it in a blue chip. |
| Hide Unused checkbox | Filters the graph to only nodes with at least one connection. |
| Auto-Match button | Walks every unconnected pin that has a characteristic defined on it, asks the matching engine for a compatible channel from the current station, and creates the connection. Pins without a characteristic are skipped silently. |
| Clear All button | Removes every connection from the page. No file changes. |

## Design Surface

An [ECharts](https://echarts.apache.org/) graph showing UUT pins on
the left and instrument channels on the right, with wires drawn
between connected nodes. Three interactions:

- **Click a pin** — selects it. Status bar shows "Wiring: \<pin\>".
- **Click a channel** while a pin is selected — creates the
  connection and clears the selection.
- **Click a wire** — opens the connection in the right-side
  properties drawer. The drawer shows the connection's fields
  (Point Name, UUT Pin, Net, Instrument, Channel, optional
  Terminal) as read-only inputs with a Delete Connection button —
  it's a remove-or-leave-alone affordance, not an edit form.

When no part is selected and no instruments are loaded, the
graph is replaced with a hint: "Select a part and load a station
to begin."

## Bottom tabs

Two tabs (Connections and YAML Preview) share the panel below the graph; they always reflect the
current graph state.

### Connections tab

A table of every current wire on the fixture.

| Column | What it shows |
|---|---|
| Point | The connection point name — auto-generated from pin + role at wire time and not user-editable |
| UUT Pin | The pin on the part side |
| Net | Net / signal name (optional, free-text) |
| Instrument | The station instrument the wire terminates on |
| Channel | The channel / terminal on that instrument |

Click a row to open the same read-only-with-Delete drawer that the
graph wires open.

When the fixture has no connections, the tab shows: "No connections
yet. Wire pins to instrument channels above."

### YAML Preview tab

A live YAML preview of the wiring in a fixture file's shape: `name`, `parts` (a one-item list holding the selected part, present only when a part is selected) and `connections` (keyed by connection name, each with `instrument_role`) at the top level, with no `fixture:` wrapper. Cross-check it against the [Fixture YAML schema](../configuration.md#fixture--fixturesidyaml). The preview does not hold everything a fixture file can, such as `stations:`, `uut_resource_name:`, `sites:` or further parts, so copy the connections into your file rather than replacing the file.

When the fixture has no connections, the tab shows: "No connections
to preview."

## Pre-fill via URL

The designer accepts three URL query parameters; the URL is also
kept in sync (via `history.replaceState`) as you make selections so
the current state is bookmarkable.

| Parameter | Pre-fills |
|---|---|
| `part` | The Part dropdown — `?part=<id>` |
| `station` | The Station dropdown — `?station=<id>`. Reloading a bookmarked URL restores the station it names. |
| `fixture` | Loads an existing fixture by ID — `?fixture=<id>` |

## Underlying data

- Parts come from `parts/`.
- Stations come from `stations/`.
- Fixtures are loaded from `fixtures/`; the page writes none.
- Auto-Match is the designer's own pass, built on the same capability
  model as [station matching](../../concepts/configuration/capabilities.md)
  but not the same matcher. Signal and power pins get a channel whose
  capability satisfies the pin's characteristic; each channel is used
  once and readback capabilities are skipped. Ground pins are then wired
  to the LO terminals of the allocated channels.

## Common tasks

- **Draft a fixture from scratch** — pick Part + Station, click pins → click
  channels, then copy the YAML Preview into a new file under `fixtures/`.
- **Iterate on an existing fixture** — open the designer with
  `?fixture=<id>` (or pick it from Load Fixture), make changes,
  watch the YAML Preview tab confirm the shape.
- **Generate a draft fixture quickly** — load Part + Station,
  click Auto-Match, then refine the suggestions by clicking
  individual wires.

## See also

- [Fixtures](fixtures.md) — the pages for fixture files
- [Configuration reference → Fixture YAML](../configuration.md#fixture--fixturesidyaml) — the shape of the YAML Preview
- [Concepts → Capabilities](../../concepts/configuration/capabilities.md) — the capability model Auto-Match draws on (it is not the station matcher)
- [Stations](stations.md) — the station whose instruments populate the channel side
- [Parts](parts.md) — the part whose pins populate the UUT side
