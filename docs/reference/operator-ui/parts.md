# Parts

**URLs:** `/parts` (list), `/parts/{id}`, `/parts/{id}/stations` (compatible / partial / incompatible stations for the part, with Launch buttons; under each station, its band gaps and "can't check" points), `/parts/{id}/edit` (the part editor)

A part is a hardware part number — its revision, characteristics
(named measurements with limits and units), and pin map. UUTs of this
part are tested against it. The Parts entity pages are the browser
view of the project's `parts/` directory. The part editor changes the same
files, so you can use it or a text editor.

## List — `/parts`

A table with one row per part that is either configured in the project
(a YAML file exists) or has been observed in run history (no YAML file,
only referenced by past runs). Columns:

| Column | What it shows |
|---|---|
| Status | **Configured** chip (grey) — a YAML file exists. **Observed** chip (amber) — appears in run history but has no YAML file. |
| ID | Part identifier (the part file's name) |
| Name | Human-readable name |
| Rev | Revision string (when set) |
| Chars | Count of characteristics defined on the part; `—` for Observed rows |
| Runs | Total runs that have tested this part |
| Passed | Run count with outcome `passed` |
| Failed | Run count with outcome `failed` |
| Last Run | Most recent run start timestamp, browser-local time |

Above the table, a filter card with **All / Configured / Observed** buttons
narrows the view. The active filter is mirrored into the URL so the view is
bookmarkable.

Clicking a Configured row jumps to the detail view at `/parts/{id}`.
Observed rows are not clickable — no YAML exists to display.

**New** opens the editor on a new part, `new_part` (then `new_part_2`, and so
on), with the cursor in its file name. Nothing is written until you save it.

When no parts are configured or observed, the table is replaced with a card
saying to press New or to add a file in `parts/`.

## Detail — `/parts/{id}`

A Part Information card (an Edit button that opens the editor, a Back button, a `Rev <x>` badge when set, ID, name,
File to edit and description), then a tab strip
with three tabs:

| Tab | Content |
|---|---|
| Pins | The part's pin map (one row per pin: Pin, Designator, Type, Net, Description). Pin is the key the part file names the pin by; Type is `signal`, `power`, `ground` or `reference`. |
| Characteristics | One row per characteristic: name, function, direction, units, limit shape |
| Stations | Compatible stations + the required capabilities the matcher resolved against. Each entry is a card with a View button that opens the matching station detail page. |

File to edit is the part's YAML file, relative to the project. A station file
that fails to load is named in one line on the Stations tab, and the tab
lists the stations that did load.

When the URL points at a missing part, the page shows a "Part
not found." card.

## Editor — `/parts/{id}/edit`

Changes are kept in the browser tab, not in the files. **Save** shows what will
change in each file and writes only when you press Save again. Undo and Redo
take back and repeat one change at a time; Ctrl+Z and Ctrl+Shift+Z do the same.
Closing the tab with unsaved changes makes the browser ask first.

| Part of the page | What you do there |
|---|---|
| Specs | One row per condition row of each characteristic: Low, Middle, High, ± and unit. Type in a cell, or paste rows copied from a datasheet (low, middle, high) into one. |
| Spec panel | Function, unit, direction, pin and datasheet reference; condition rows; the steps and fixtures that use the spec; the file as it will be saved. |
| Pins | Location, net and type of each pin, and buses. |
| Settings | The file name (in the title), name, part number, revision, datasheet, schematic, driver, description, and the part this one builds on. |

A spec row with no tolerance judges nothing, because the part does not say how it
is judged: its strip has no limits, a thin mark at the middle value and every past
reading in grey. A reading is red only where the row has a low or a high and the
reading is outside them.

A part stores a middle value and one tolerance. A tolerance is a number
(`0.06`), a percentage (`2%`) or both (`1% + 0.01`). Typing Low or High sets
the tolerance, so both ends move. Three pasted columns must be even around the
middle one.

**Building on another part.** Inherited rows are shown in italics. Changing one
copies it into this part. Deleting one leaves it out of this part, and Settings
offers to take it back.

**Renaming the file.** Type another name in the title of Settings. The file's text
is kept as it is, and Save shows one rename. A file that another part builds on, or
that a fixture lists under `parts:`, is not renamed; the note names those files.
A part file without its own `part_number` takes its part number from the file name,
so renaming it changes the part number.

**Renaming and deleting.** A renamed pin, spec or bus stays where it is in the file,
with its comments. A pin that a spec, bus or fixture connection uses cannot be
renamed or deleted. A spec that a step names (in a sequence, profile or test sidecar
file) cannot be renamed or deleted while no other part has a spec of that name; when
another part has one, the change is made and the note lists the steps. Leaving an
inherited spec out of a part is always allowed, because the part it comes from keeps
it. Python test code is not searched.

**Past readings.** The strip beside a spec shows up to 140 of the newest stored
readings for the part number, including readings from simulated runs. A reading
is shown only when its step and measurement name have only ever referred to one
spec, and a spec shows none when its readings were recorded in different units.

**Save is off** while your changes add a problem that `testerkit validate` would
report. The **left** button lists what is still needed. If a file changed on
disk after you started editing, Save is refused: drop your changes, then make
them again.

## Underlying data

Parts are stored as YAML in `parts/<id>.yaml`, flat or in a subfolder.

For the YAML schema, see
[Configuration reference → Parts](../configuration.md#part--partsidyaml).
For the concept, see [Concepts → Parts](../../concepts/configuration/parts.md).

## Common tasks

- **Add a characteristic** — press Edit, then **+ Add a spec**; or edit the file
  the detail page names (`parts/<id>.yaml`), which the page picks up on next
  load.
- **Check which stations can run this part** — pre-fill the
  [Launch Test](launch.md) page with `?part=<id>` and read the
  Station hint.

## See also

- [Configuration reference → Parts](../configuration.md#part--partsidyaml)
- [Concepts → Parts](../../concepts/configuration/parts.md)
- [Launch Test](launch.md) — start a run for a part
