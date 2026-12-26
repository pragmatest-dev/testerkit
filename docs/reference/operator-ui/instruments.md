# Instruments

**URLs:** `/instruments` (list), `/instruments/{id}` (detail),
`/instruments/{id}/edit` (the instrument definition editor)

**New** in the page header opens the [editor](#editor--instrumentsidedit) on a new
definition.

The Instruments page has two tabs: **Catalog** (instrument types
— the templates that describe what an instrument can do) and
**Inventory** (physical assets — individual units with serial
numbers, calibration dates, manufacturer / model).

## List — `/instruments`

### Catalog tab (default)

A table with one row per instrument type (class, such as `dmm` or `psu`) among the project's instrument definitions; when several definitions share a type, only the first is listed.
| Column | What it shows |
|---|---|
| Type | The instrument class (`dmm`, `psu`, ...) |
| Name | Human-readable name |
| Description | Description, when set |
| Capabilities | Count of capability entries (function + direction pairs the instrument supports) |

Click a row to open `/instruments/{type}` — the catalog-type detail
view with the full capability list. When the catalog is empty, the
table is replaced with a card: run
`testerkit instrument new --from generic_dmm`, or add `instruments/<id>.yaml`.

### Inventory tab

A table with one row per physical instrument that is either configured
in the project (an instrument asset file exists) or has been observed in run
history (no asset file, only referenced by past runs). Station and fixture
assets are not listed here. A configured asset and a run's instrument are the
same row when their definition and serial number match. Columns:

| Column | What it shows |
|---|---|
| Status | **Configured** — an instrument asset file exists. **Observed** — appears in run history with a serial but has no asset file. |
| ID | The asset's file name without `.yaml`; for an observed instrument, `<definition>_<serial>` |
| Definition | The instrument definition the unit is a copy of (`instrument:` in the asset) |
| Manufacturer / Model | From that definition |
| Serial | The asset's `serial_number` |
| Cal Due | `cal_due` from the asset, ISO 8601 |
| Cal Lab | `cal_lab` from the asset |
| Runs | Total runs that have used this instrument |
| Last Run | Most recent run start timestamp, browser-local time |

**Edit** opens the [asset editor](assets.md), where assets are added and changed.

Above the table, a filter card with **All / Configured / Observed** buttons
narrows the view. The active filter is mirrored into the URL so the view is
bookmarkable.

A file in `assets/` that fails to load is listed as a row with status `error`
and the problem in a Problem column. When any file has problems, a
**⚠ N with problems** button in the page header filters both tabs to those rows
(`?status=problems`).

Clicking a Configured row jumps to the asset detail view at `/instruments/{id}`.
Observed rows are not clickable — no YAML file exists to display. A problem row
opens the same URL, which shows the file's error. A broken station or fixture
asset file also appears as a problem row here, although working station and
fixture assets are not listed.

When no instrument assets are configured or observed, the tab shows a blue
hint card: add `assets/<name>.yaml` with `instrument: <definition>` and
`serial_number:`, or run `testerkit station setup`.

## Detail — `/instruments/{id}`

The same URL resolves either a catalog type OR a physical asset
depending on what `{id}` matches; the page picks the right shape
automatically:

- **Catalog type** — info card (an **Edit** button that opens the editor, and File
  to edit, the definition's YAML file)
  followed by a tab strip with three tabs:

  | Tab | Content |
  |---|---|
  | Capabilities | One row per capability: Capability, Function, Direction, Specs, Qualifiers, Params, Description. Click a row to open its signals, conditions, controls, attributes and specs. |
  | SCPI Commands | A placeholder: it always reads "No SCPI commands defined." |
  | Simulation | A placeholder: it always reads "No simulation configuration." |

- **Asset** — an info card (an **Edit** button that opens the
  [asset editor](assets.md), File to edit, Kind, Definition, Serial, Location),
  followed, for an instrument asset with any calibration field set, by a
  Calibration card (due date, last calibration, certificate, lab). `{id}` is
  the asset's file name. The page opens an instrument, station or fixture
  asset; Kind says which.

## Editor — `/instruments/{id}/edit`

The editor changes one file in `instruments/`; the file list in the top bar picks
it. `{id}` is the file's name. It lists every definition file, also those the
Catalog tab leaves out because another has the same type. **New** starts
`new_instrument` (then `new_instrument_2`, and so on); it cannot be saved until it
has a maker, a model and a type.

| Part of the page | What you do there |
|---|---|
| Ranges | One row per thing it measures or supplies. Type **From** and **To** in the row, with a prefix if you like (`100u`, `1.5 M`). The ruler marks each value that the condition rows of your parts' specs ask for, red when outside the range. A typed value with a unit (`5 mV`) is refused: the unit is picked separately. |
| Range panel | What it is, whether it measures or supplies it, From, To and unit; accuracy, with what it comes to at the whole, half and a tenth of the range, or why there is no table; the part specs that ask for it; the file. |
| Channels | Each channel's terminals, connector and ground. |
| Channel panel | Label, terminals, connector, ground, the fixture wires on it, and its name in the title. |
| Settings | The file name (in the title), name, maker, model, type, driver, datasheet, description, the definition it builds on, and the stations that have one. |

A row shows the first signal of a capability. Its other signals, conditions,
attributes and spec bands are in the file and the YAML tab; change them in a text
editor.

**Changing what a range is.** When the new function's unit has the same base unit, the
numbers stay. Otherwise the range's ends, accuracy, resolution and spec bands are
cleared, the note says so, and Undo brings them back.

**Building on another definition.** Inherited rows are in italics. A file that
states no capabilities of its own gets the whole list copied into it when you
change one, and the note says how many lines. A channel you delete from an inherited definition is left out with
`name: null`, and Settings offers to take it back.

**Renaming and deleting a channel.** A channel that a fixture connection or a
sequence step names, also through a definition that builds on this one, is not
renamed or deleted. An inherited channel is renamed where it is declared. Renaming
or deleting a channel also changes the `channels:` lists of the capabilities.
Deleting the only channel of a capability is refused; delete that range first.

[Values that can never be right](../configuration.md#values-that-are-refused) are not taken.

**Renaming the file.** A file that a station role, an asset, a fixture or another
definition names is not renamed; the note names them.

Saving, undo and unsaved changes work as in the
[part editor](parts.md#editor--partsidedit).

## A file that does not load

A broken instrument definition or asset file is a row with its problem on its
tab. A broken station or fixture file that an asset names is one line on the
Inventory tab, and an instrument asset's page names a broken station file in one
line above Linked Stations.

## Underlying data

- Catalog types come from the project's `instruments/` directory only. The
  shipped generic definitions are templates:
  `testerkit instrument new --from generic_dmm` copies one into the project.
- Inventory assets come from the instrument assets in `assets/**/*.yaml`,
  plus observed-only instruments seen in run history (no YAML file)

For the YAML schemas, see [Instrument definition schema](../instruments/schema.md) for
catalog types and [Models → `AssetFile`](../data/models.md#assetfile)
for asset files.

## Common tasks

- **Add a new instrument type to the project's catalog** — run
  `testerkit instrument new <name> --from generic_dmm` and edit the file it
  writes in `instruments/`.
- **Discover instruments on the bench** — run `testerkit station setup`
  from the project root; it scans for instruments, asks a role for each
  and a calibration due date for each that reports a serial, and after
  you confirm writes the station YAML, a definition for any new model,
  and an instrument asset for each due date you gave.
- **Check calibration status** — the Inventory tab's Cal Due
  column, sorted ascending, surfaces what's about to expire.

## See also

- [Instrument definition schema](../instruments/schema.md)
- [Concepts → Capabilities](../../concepts/configuration/capabilities.md) — how
  catalog capabilities feed station ↔ part matching
- [`testerkit station setup`](../cli.md#testerkit-station-setup) — discover
  instruments and write the station, definitions and asset YAML
- [`testerkit station check`](../cli.md#testerkit-station-check) — connect each
  role and report identity, asset match and calibration
