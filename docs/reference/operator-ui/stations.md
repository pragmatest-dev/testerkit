# Stations

**URLs:** `/stations` (list), `/stations/new`, `/stations/{id}`, `/stations/{id}/edit`

A station is a bench — the set of instruments at a physical location
that run tests against UUTs. The Stations entity pages are the
browser surface for configuring them. Test engineers usually author
station YAML directly in `stations/*.yaml`; the UI exists for quick
edits, bench operators who don't want to touch YAML, and a usage
overview that the YAML files don't give you on their own. The station id
is the YAML file name.

## List — `/stations`

A table with one row per station that is either configured in the project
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

A **New Station** button at the top right jumps to `/stations/new`.
Clicking a Configured row jumps to the detail view at `/stations/{id}`.
Observed rows are not clickable — no YAML exists to display.

When no stations are configured or observed, the table is replaced with an
empty-state card explaining the entity and offering a Create Station button.

## Detail — `/stations/{id}`

A Station Information card with Back and Edit buttons (no Delete), a badge
with the station's last run time (or "No runs from this station yet"), and the
fields Station ID, Name (the ID when the file has no `name:`), Location, Base
and Description. Below it a tab strip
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

## Edit — `/stations/{id}/edit`

A header bar with the station name and a "Changes auto-saved" hint
(changes save as you type — there's no Save button). Below the
header, a tab strip with two tabs:

| Tab | Content |
|---|---|
| Info | Name, Location, Description. Station ID is read-only after creation. |
| Instruments | One expandable row per role with Driver, Resource name, Type, Definition, Serial number and a Mocked checkbox. An "Add Instrument" button opens a dialog with Name, Type, Definition, Driver (Python import path), Resource name, Serial number and Mocked. |

Type and Definition are dropdowns. Type lists the known instrument types;
Definition lists the catalog entries in the project and can be cleared. A
value already in the file that is not in either list is kept and shown.

The page keeps a station's `base:` line and writes a `base:` file sparse: the
file keeps what it already held plus what the form changed. A role the variant
did not write and you did not change stays inherited. A role you change is
written whole, replacing the inherited one. The Edit page has no control for deleting
a role; to drop an inherited role from a variant, write `<role>: null` for it in the YAML. Empty Location
and Description fields are not written. `hostname` and `timezone` are not
editable here; the page keeps their values when it saves, so set them in the
YAML.

## New — `/stations/new`

A single form with the same Info fields as Edit, plus an editable
Station ID at the top (renaming after creation means delete +
recreate). The ID takes lowercase letters, numbers and hyphens, and a
duplicate is refused; Name is required. Its Add Instrument dialog has Name,
Type, Definition, Resource name, Serial number and Mocked; it has no Driver
field, so add the driver on the Edit page. A role needs a Resource name
or Mocked ticked; a role with neither fails validation when you click Create
Station, and a failed role creates no station file. After creation, the page redirects to `/stations/{id}`.

## Underlying data

Stations are stored as YAML in `stations/*.yaml` under the project
root. The Edit and New forms write to these files directly; the
List + Detail views read them. Changes outside the UI (e.g. you edit
the YAML in an IDE) are picked up on next page load.

`GET /api/stations` and the MCP station listing return the same object:
each station with its `id`, plus a `problems` list for the files that did not
load. `GET /api/stations/{id}` returns the station with its `id`.

For the YAML schema, see
[Configuration reference → Stations](../configuration.md#station--stationsidyaml).
For the concept, see [Concepts → Stations](../../concepts/configuration/stations.md).

## Common tasks

- **Add a new instrument to a station** — open `/stations/{id}/edit`,
  click Add Instrument, fill the dialog.
- **See yield by station** — the List view's Passed and Failed
  columns give a quick read; the [Metrics → Yield](metrics.md#yield)
  tab grouped by station gives the full picture.

## See also

- [Configuration reference → Stations](../configuration.md#station--stationsidyaml)
- [Concepts → Stations](../../concepts/configuration/stations.md)
- [Launch Test](launch.md) — pick a station and start a run
