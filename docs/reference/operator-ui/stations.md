# Stations

**URLs:** `/stations` (list), `/stations/{id}`, `/stations/{id}/edit` (the station editor)

A station is a bench — the set of instruments at a physical location
that run tests against UUTs. The Stations entity pages are the
browser view of them. The list and detail pages add a usage overview that the
YAML files don't give you on their own, and the [editor](#editor--stationsidedit)
changes those files. You can also author `stations/*.yaml` by hand, or run
[`testerkit station setup`](../cli.md#testerkit-station-setup). The station id
is the YAML file name.

## List — `/stations`

**New** starts a station in the editor. A table with one row per station that is either configured in the project
(a YAML file exists) or has been observed in run history (no YAML file,
only referenced by past runs). Columns:

| Column | What it shows |
|---|---|
| Status | **Configured** chip (grey) — a YAML file exists. **Observed** chip (amber) — appears in run history but has no YAML file. |
| ID | Station identifier (the file name) |
| Name | The file's `name:`; the ID when the file has no `name:` |
| Base | The station definition this one builds on (`base:`), blank when it has none |
| Location | Physical location, when set |
| Instruments | Count of roles on the station; `—` for Observed rows |
| Runs | Total runs that have used this station |
| Passed | Run count with outcome `passed` |
| Failed | Run count with outcome `failed` |
| Last Run | Most recent run start timestamp, browser-local time |

Above the table, a filter card with **All / Configured / Observed** buttons
narrows the view. The active filter is mirrored into the URL so the view is
bookmarkable.

A station file that is a [template](../../concepts/configuration/stations.md#templates)
(another station names it in `base:`) is a Configured row like any other; the
page does not mark it. Look for its ID in the Base column of the stations built on it.

A station file that fails to load does not hide the rest of the list. The
header shows a **⚠ N with problems** chip, the table gains a Problem column,
and each broken file gets a row with status `error` and the file path plus
the first line of the problem. The chip toggles `?status=problems`, which
shows only those rows. The full message with its fix is on the broken
station's detail page.

Two files that give the same station ID (for example `stations/bench-a.yaml` and
`stations/lab/bench-a.yaml`) are both problem rows, each reading
`station id 'bench-a' is also defined in <the other file>`. Neither appears as a
station until one is renamed.

Clicking a Configured row jumps to the detail view at `/stations/{id}`.
Observed rows are not clickable — no YAML exists to display.

When no stations are configured or observed, the table is replaced with an
empty-state card: run `testerkit station setup`, or add `stations/<id>.yaml`.

## Detail — `/stations/{id}`

A Station Information card with **Edit** and Back buttons, a badge
with the station's last run time (or "No runs from this station yet"), and the
fields Station ID, Name (the ID when the file has no `name:`), Location, Base,
File to edit (the station's YAML file, relative to the project) and Description. Below it a tab strip
with three tabs, and a **Start Test** button that opens
[Launch Test](launch.md) with this station selected.

| Tab | Content |
|---|---|
| Instruments | One row per role: Name, Driver, Definition, Resource name, Pinned serial number, Manufacturer / Model, Serial, Cal Due, Status |
| Capabilities | A table of what this station's instruments can measure or source: Instrument, Capability, Function, Direction |
| Recent Runs | A run table scoped to this station (UUT, Project, Started, Outcome) |

On the Instruments tab, Definition, Resource name and Pinned serial number
are the role's `definition`, `resource_name` and `serial_number` keys.
Manufacturer / Model, Serial and Cal Due come from the instrument definition and the asset record matching the role's definition and serial;
Status reads **Mocked** for a role with `mock: true` and **Ready** otherwise.
The page shows the station with its `base:` resolved, so inherited roles
appear as if the variant had written them.

When the URL points at a station that doesn't exist, the page shows
a "Station not found." card. When the file exists but fails to load, the page
shows an error card with the file, the field and the fix.

## Editor — `/stations/{id}/edit`

The editor changes a station file. The bar above has the station dropdown, **Settings**,
**New**, undo, redo and Save. No instrument is contacted from this page.

### Instruments

One card for each role: the instrument, its address, how much of its calibration period
has gone, and its channels with the pins that fixtures wire to them. The calibration is
that of the asset file with the role's definition and serial number, the one a run
takes; the card says when there is no serial number or no such file. A card marked **simulated** has `mock: true`,
and a dashed one comes from the station this one builds on. **+ Add an instrument** adds
a role named `new_role`.

Pick a card to set it up:

| Tab | What you do there |
|---|---|
| Settings | Choose the instrument definition, or a type when it is not in the list; the address, serial number (type it, or pick the serial number of an asset from the field's list) and driver; whether to use it for real or always simulate it. Turning simulation off removes what turning it on copied from the base station. |
| Simulated readings | What each method answers when a run is simulated, with an optional spread around a number. An answer that is text stays text. In a new reading, `true` and `false` are read as such, digits with a leading zero stay text, and a number is a number. A [spread below zero](../configuration.md#values-that-are-refused) is not taken. |
| Used by | The fixture connections that go through this role. |
| YAML | The file as it will be saved. |

The role name is the title of the panel. Type another to rename it. Spaces and other
characters that a name cannot have become `_`.

A role cannot be renamed or deleted while something names it: a fixture's wiring, a
station asset, a sequence, a profile or a test sidecar. The note says which. Python tests that ask for a role by name are not searched, so check them yourself.
A change to a role that comes from the base station copies the role into this file,
and the note says how many lines were copied.

A role that comes from the base station is renamed there; deleting it here writes
`name: null`, and **Settings** offers to bring it back. A role that this file replaces has
a button that returns it to the base's.

### Compare stations

A table of every station's roles, side by side, with the current one highlighted. It
shows each instrument's model, serial number, and how long is left when its calibration
runs out within 30 days. Pick a cell to open that station's role.

### Settings

What the station builds on, its name, location, computer name, time zone, maker, model,
revision and description, and the file name. Renaming the file is refused while a fixture,
a profile, a station asset, another station's `base:` or `default_station` names it.

### Saving

Changes are not written to the files as you type. **Save** shows what will change in each
file and writes only when you press Save again. Save is off while a change adds a problem
that `testerkit validate` would report, such as a role with no driver and no address that
is not simulated; the **left** button lists them. Saving, undo and unsaved changes work as
in the [part editor](parts.md#editor--partsidedit).

## Underlying data

Stations are stored as YAML in `stations/*.yaml` under the project
root. The list, detail and editor pages read them. Changes you make to the YAML
are picked up on next page load.

`GET /api/stations` and the MCP station listing return the same object:
each station with its `id`, plus a `problems` list for the files that did not
load. `GET /api/stations/{id}` returns the station with its `id`.

For the YAML schema, see
[Configuration reference → Stations](../configuration.md#station--stationsidyaml).
For the concept, see [Concepts → Stations](../../concepts/configuration/stations.md).

## Common tasks

- **Add a new instrument to a station** — **+ Add an instrument** in the editor, or add
  the role under `instruments:` in the file the detail page names, or run
  `testerkit station setup`.
- **See yield by station** — the List view's Passed and Failed
  columns give a quick read; the [Metrics → Yield](metrics.md#yield)
  tab grouped by station gives the full picture.

## See also

- [Configuration reference → Stations](../configuration.md#station--stationsidyaml)
- [Concepts → Stations](../../concepts/configuration/stations.md)
- [Launch Test](launch.md) — pick a station and start a run
