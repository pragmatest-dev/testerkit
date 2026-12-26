# Part editor

The part editor changes a [part file](../parts/parts.md). Open it at `/parts/<part>/edit`, with **Edit** on a part's page, or **New** on the [Parts](parts.md) screen. A new part is `new_part` (then `new_part_2`), with the cursor in its file name. [Editing files](editing.md) covers saving, undo and renaming.

## Parts of the page

| Part | What you do there |
|---|---|
| Specs | One row per condition row of each characteristic: Low, Middle, High, ± and unit. Type in a cell, or paste rows from a datasheet. |
| Spec panel | Function, unit, direction, pin and datasheet reference; condition rows; the steps and fixtures that use the spec; the file as it will be saved. |
| Pins | Location, net and type of each pin, and buses. |
| Settings | The file name (in the title), name, part number, revision, datasheet, schematic, driver, description, and the part this one builds on. |

## Tolerances

A part stores a middle value and one tolerance: a number (`0.06`), a percentage (`2%`) or both (`1% + 0.01`). Typing Low or High sets the tolerance, so both ends move. Write decimals with a point; a number with a comma is refused.

A row with no tolerance judges nothing, because the part doesn't say how it is judged. Its strip has no limits, a thin mark at the middle value and every past reading in grey.

## Pasting

Each line fills one row, from the row you paste into downwards. The columns are low, middle and high. Low and high must be even around the middle. A middle on its own removes the row's tolerance. Blank lines take no row. The note names every line that is not used, with the reason.

## Ranges that touch

When the upper end of one row's range is the lower end of the next, the value belongs to the upper row. The lower row is saved as "up to but not including".

## Building on another part

Inherited rows are in italics. Changing one copies it into this part. Deleting one leaves it out of this part, and **Settings** offers to take it back. Choosing another part to build on, or none, says how many specs and pins are gone, with Undo.

## Renaming and deleting

A renamed pin, spec or bus stays where it is in the file, with its comments. A pin that a spec, bus, fixture connection or part that builds on this one uses can't be renamed or deleted, also when it is named inside a range such as `D[0:7]`.

A spec that a step names can't be renamed or deleted while no other part has a spec of that name. When another part has one, the change is made and the note lists the steps. Leaving an inherited spec out of a part is always allowed. Python test code is not searched.

A file that another part builds on, or that a fixture lists under `parts:`, is not renamed. A part file without its own `part_number` takes it from the file name, so renaming it changes the part number.

## Past readings

The strip beside a condition row shows up to 140 of the newest saved readings for the part number, from every revision and also from simulated runs. A reading is red only where the row has a low or a high and the reading is outside them.

A reading is drawn on the row that a run would take at the conditions recorded with it, and judged by that row. It is not drawn when:

- it didn't record every condition the rows name, or no row holds its conditions
- it can't be told apart from another reading with the same time and value
- its step and measurement name have referred to more than one spec

A spec shows no readings when they were recorded in different units, or when two parts have the same part number.

## Related pages

- [Parts](parts.md): the screen that lists them.
- [Characteristics](../parts/characteristics.md): what a specified value says.
- [Editing files](editing.md): saving, undo and unsaved changes.
