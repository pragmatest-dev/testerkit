# Part editor

The part editor changes a [part file](../parts/parts.md). Open it at `/parts/<part>/edit`, with **Edit** on a part's page, or **New** on the [Parts](parts.md) screen. A new part is `new_part` (then `new_part_2`), with the cursor in its file name. [Editing files](editing.md) covers saving, undo and renaming.

## Parts of the page

| Part | What you do there |
|---|---|
| Specs | One row per condition row of each characteristic: Low, Nominal, High, ± and unit. Type in a cell, or paste rows from a datasheet. |
| Spec panel | Function, unit, direction, pin and datasheet reference; condition rows; the steps and fixtures that use the spec; the file as it will be saved. |
| Pins | Location, net and type of each pin, and buses. |
| Settings | The file name (in the title), name, part number, revision, datasheet, schematic, driver, description, and the part this one builds on. |

## Values and tolerances

A row is judged by its Low and High, or by its Nominal value with a tolerance, not both. A tolerance is a number (`0.06`), a percentage (`2%`) or both (`1% + 0.01`). With a tolerance, Low and High show the ends it gives. To type your own ends, clear the tolerance first. With a tolerance, Nominal can't be emptied. Write decimals with a point; a number with a comma is refused.

A row of a part file can have a unit of its own, such as mV in a spec in V. The page shows and takes its numbers in the spec's unit and saves them in the row's.

A row with only a nominal value judges nothing by itself. Its strip has no limits, a thin mark at the nominal value and every past reading in grey. A band's `typical` value has no cell; the editor keeps it in the file.

## Pasting

Each line fills one row, from the row you paste into downwards. A header line in the paste says which column is which: Min to Low, Typ to the band's `typical`, Nom to Nominal and Max to High. A unit in a Unit column or in a heading, such as `Max (uA)` or `Min mV`, is checked, not converted: a line whose unit isn't the spec's is left out. So is a line under a value heading with any other word beside `min`, `typ`, `nom`, `max` and the like. A header with a tolerance or accuracy column, which paste can't take, or with two columns for one value stops the whole paste. Other columns are ignored, and values the header doesn't name stay as they are.

A line with more cells than the columns is left out, unless the only extra cell is the spec's own unit.

Without a header, the columns are low, nominal and high, and the note says that the middle column was taken as nominal. With two columns they are low and high, and the row's nominal value is removed.

An empty cell removes that value from the row, and pasted ends remove the row's tolerance. Blank lines take no row. The note names every line that is not used, with the reason, and every row that loses an end or its tolerance, or now judges nothing.

## Ranges that touch

When the upper end of one row's range is the lower end of the next, the value belongs to the upper row. The lower row is saved as "up to but not including".

## Building on another part

Inherited rows are in italics. Changing one copies it into this part. Deleting one leaves it out of this part, and **Settings** offers to take it back. Choosing another part to build on, or none, says how many specs and pins are gone, with Undo.

## Renaming and deleting

A renamed pin, spec or bus stays where it is in the file, with its comments. A pin that a spec, bus, fixture connection or part that builds on this one uses can't be renamed or deleted, also when it is named inside a range such as `D[0:7]`.

A spec that a step names can't be renamed or deleted while no other part has a spec of that name. When another part has one, the change is made and the note lists the steps. Leaving an inherited spec out of a part is always allowed. Python test code is not searched.

A file that another part builds on, or that a fixture lists under `parts:`, is not renamed. A part file without its own `part_number` takes it from the file name, so renaming it changes the part number.

## Past readings

The strip beside a condition row shows up to 140 of the newest saved readings for the part number, from every revision and also from runs with mock instruments. A reading is red only where the row has a low or a high and the reading is outside them.

A reading is drawn on the row that a run would take at the conditions recorded with it, and judged by that row. It is not drawn when:

- it didn't record every condition the rows name, or no row holds its conditions
- it can't be told apart from another reading with the same time and value
- its step and measurement name have referred to more than one spec

A spec shows no readings when they were recorded in different units, or when two parts have the same part number.

## Related pages

- [Parts](parts.md): the screen that lists them.
- [Characteristics](../parts/characteristics.md): what a specified value says.
- [Editing files](editing.md): saving, undo and unsaved changes.
