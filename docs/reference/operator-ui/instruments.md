# Instruments

**URLs:** `/instruments` (list), `/instruments/new`, `/instruments/{id}` (detail), `/instruments/{id}/edit`

The Instruments page has two tabs: **Catalog** (instrument types
— the templates that describe what an instrument can do) and
**Inventory** (physical assets — individual units with serial
numbers, calibration dates, manufacturer / model).

## List — `/instruments`

### Catalog tab (default)

A table with one row per instrument type (class, such as `dmm` or `psu`) among the project's instrument definitions; when several definitions share a type, only the first is listed. A **New Instrument** button sits in the header.

| Column | What it shows |
|---|---|
| Type | The instrument class (`dmm`, `psu`, ...) |
| Name | Human-readable name |
| Description | Description, when set |
| Capabilities | Count of capability entries (function + direction pairs the instrument supports) |

Click a row to open `/instruments/{type}` — the catalog-type detail
view with the full capability list. When the catalog is empty, the
table is replaced with a card offering a Create Instrument button.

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

- **Catalog type** — info card followed by a tab strip with three
  tabs:

  | Tab | Content |
  |---|---|
  | Capabilities | One row per capability: Capability, Function, Direction, Specs, Qualifiers, Params, Description. Click a row to open its signals, conditions, controls, attributes and specs. |
  | SCPI Commands | A placeholder: it always reads "No SCPI commands defined." |
  | Simulation | A placeholder: it always reads "No simulation configuration." |

- **Asset** — an info card (File, Kind, Definition, Serial, Location),
  followed, for an instrument asset with any calibration field set, by a
  Calibration card (due date, last calibration, certificate, lab). `{id}` is
  the asset's file name. The page opens an instrument, station or fixture
  asset; Kind says which.

## Edit — `/instruments/{id}/edit`

Only resolves for catalog types; assets are edited by hand-editing
the `assets/<name>.yaml` file directly.

A tab strip with four tabs:

| Tab | Content |
|---|---|
| Info | Type (read-only), name, description. Icon and Driver Class are shown but not saved. |
| Capabilities | Add / edit / delete capability entries |
| SCPI Commands | Not saved: the tab starts empty and anything entered is discarded |
| Simulation | Not saved: the tab starts empty and anything entered is discarded |

Changes to the saved fields save automatically. A save rewrites the definition with manufacturer `User` and the name as its model, so edit a definition's manufacturer and model in its YAML file, not here.

## New — `/instruments/new`

A form for creating a new catalog type. Sets type, name and
description (the icon selector only changes the preview); the new definition
starts with manufacturer `User`, the name as its model and no capabilities. After creation,
the page redirects to the Edit surface (`/instruments/{type}/edit`) to add them.

## Underlying data

- Catalog types come from the project's `instruments/` directory only. The
  shipped generic definitions are templates:
  `testerkit instrument new --from generic_dmm` copies one into the project.
- Inventory assets come from the instrument assets in `assets/**/*.yaml`,
  plus observed-only instruments seen in run history (no YAML file)

For the YAML schemas, see [Instrument definition schema](../instruments/schema.md) for
catalog types and [Models → `AssetFile`](../data/models.md#model-assetfile)
for asset files.

## Common tasks

- **Add a new instrument type to the project's catalog** — open
  `/instruments/new`, fill the type form.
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
- [`testerkit station setup`](../cli.md#cli-station-setup) — discover
  instruments and write the station, definitions and asset YAML
- [`testerkit station check`](../cli.md#cli-station-check) — connect each
  role and report identity, asset match and calibration
