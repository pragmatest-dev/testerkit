# System Designer

**URL:** `/designer`

The System Designer is the visual surface for wiring a part's
UUT pins to a station's instrument channels. Pick a part, pick
a station, click a pin, click an instrument channel — the page
draws the wire and auto-saves a fixture YAML to disk.

The bottom of the page has two tabs (Connections, YAML Preview) that
always reflect the current graph state.

> **Experimental.** The System Designer is less mature than the rest
> of TesterKit, and the screen carries an "Experimental" banner. Expect
> rough edges, and check the saved fixture YAML before you depend on it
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
| System ID | Name of the design. Picking a part fills it with `<part_id>_system` only when it is empty (Fixture ID likewise gets `<part_id>_fixture_v1` only when empty). Auto-save needs it set. It is not written to the fixture file or to any station file, and it is not what the URL's `station=` carries (that is the station chosen in the Station dropdown). |
| Fixture ID | Identifier for the fixture YAML the designer writes on auto-save. |

**Auto-save** writes `fixtures/<fixture_id>.yaml` whenever both IDs
are set and the graph has at least one connection. It runs after:

- Adding a wire (clicking a channel node while a pin is selected)
- Auto-Match
- Clear All

Because auto-save only writes when at least one connection exists,
**Clear All does not rewrite the file to the empty state** — the saved
fixture keeps its last non-empty connections until you add the next
wire. Drawer-initiated actions (Delete Connection, Delete Pin, Delete
Instrument, editing a pin field) don't save on their own either; add a
wire to write them out.

There is no Save button anywhere on the page.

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
| Clear All button | Wipes every connection on the current fixture in memory. The saved file is not rewritten to the empty state (auto-save only writes when at least one connection exists) — the cleared state lives in the page until you add the next wire. |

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

A live YAML preview of the fixture data the designer saves to
`fixtures/<fixture_id>.yaml`. The preview shows the saved file's shape:
`name`, `parts` (a one-item list holding the selected part, present only when a part is selected) and `connections` (keyed by connection name, each with `instrument_role`) at the top level, with no `fixture:` wrapper. Cross-check this
against the [Fixture YAML schema](../configuration.md#fixture--fixturesidyaml)
to confirm the shape before you depend on the fixture in a run. Auto-save changes only `name`, `parts` and `connections`; `stations:`, `uut_resource_name:`, `sites:` and any other lines in the file stay. When a part is selected, `parts:` in the file becomes that one part, replacing any longer list. The saved `name` is the loaded fixture's own name (a new fixture gets one derived from its Fixture ID), and each connection keeps the `description`, `function` and `route` it already had.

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
- Fixtures (loaded and saved) live in `fixtures/`.
- Auto-Match is the designer's own pass, built on the same capability
  model as [station matching](../../concepts/configuration/capabilities.md)
  but not the same matcher. Signal and power pins get a channel whose
  capability satisfies the pin's characteristic; each channel is used
  once and readback capabilities are skipped. Ground pins are then wired
  to the LO terminals of the allocated channels.

## Common tasks

- **Wire a fresh fixture from scratch** — pick Part + Station,
  set Fixture ID, click pins → click channels. Save happens
  automatically.
- **Iterate on an existing fixture** — open the designer with
  `?fixture=<id>` (or pick it from Load Fixture), make changes,
  watch the YAML Preview tab confirm the shape.
- **Generate a draft fixture quickly** — load Part + Station,
  click Auto-Match, then refine the suggestions by clicking
  individual wires.

## See also

- [Fixtures](fixtures.md) — the entity reference for what gets saved
- [Configuration reference → Fixture YAML](../configuration.md#fixture--fixturesidyaml) — the schema the designer writes
- [Concepts → Capabilities](../../concepts/configuration/capabilities.md) — the capability model Auto-Match draws on (it is not the station matcher)
- [Stations](stations.md) — the station whose instruments populate the channel side
- [Parts](parts.md) — the part whose pins populate the UUT side
