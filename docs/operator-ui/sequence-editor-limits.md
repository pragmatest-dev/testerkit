# Limits in the sequence editor

In the [sequence editor](sequence-editor.md), [limits](../limits/limits.md) are typed in the list of steps or on a step's **Limits** tab.

## In the list

**Measures**, **Low**, **High** and **Unit** are typed in place: **Tab** goes right, **Enter** goes to the same cell of the next line, and an emptied cell is `none`. A name the test itself records is not typed over; a name you added is.

A block of low, high and unit copied from a spreadsheet can be pasted on a cell. It fills that line and the lines below it, over several steps, and one **Undo** takes it back. A value that is not a number, an unknown unit or too many columns refuses the whole block and names the cell. A line that takes no typed limit is left as it is, and the note names it.

On a narrow window, limits are edited in the panel and the list shows a summary.

## Limits tab

Each measurement of a test has a block. Its dropdown says how the limit is written:

| Form | What you set | What the file gets |
|---|---|---|
| **From the part** | A spec of the project's parts | `characteristic:`, no numbers |
| **Low, high** | Low, high, unit | `low`, `high`, `unit` |
| **Nominal ±** | Nominal, percent, unit | `nominal`, `tolerance_pct`, `unit` |
| **Only record** | nothing | `name: null`: recorded, not judged |

A nominal and its tolerance are written once both are filled in. A form or measurement with no numbers yet is kept by the page only, says **not written yet**, and is gone when the page is loaded again. A written `tolerance_abs` is kept. Bands, a comparator, a guardband and a `{param:}` value show as text and are edited in the file.

**+ Add a measurement** takes any name and suggests the names that past results hold for the step. A name found neither in the test nor in past results gets a note with a near name when there is one, and **Save** works.

A limit is stated whole. Typing over one that comes from the test's code, the whole sequence or the part writes the step's own limit, with the other side and the unit. **↺** removes the step's own limit, and the panel shows what then holds. An emptied cell is refused when it would bring another limit back. Under the step's own limit, the panel strikes through the limits it replaces.

A `low` above `high` is written, marks both fields and holds **Save**.

## Colors

- **Blue** numbers come from the part. A sequence names no part, so they are shown only when every part with that spec gives the same; otherwise the line says **from the part** and the panel lists each part.
- **Black** numbers are stated by the step.
- **Grey italic** numbers are a limit of the whole sequence, of the test's code or of the default profile.

Empty cells mean that nothing sets a limit: the reading is recorded and not judged, unless the run's phase requires limits. A limit written `name: null`, and a name that the test only records with `measure`, say **recorded, not judged**. A limit that the test hands to the call, `verify(..., limit=...)`, is a default: it shows in grey italic where the step, the sequence and the default profile set none, and a typed limit replaces it. When the test builds that limit while it runs, the line says **in the test**; choose a form on the **Limits** tab to replace it.

The page reads a test's markers without running it. When it can't read all of them, a measurement that no file sets a limit for says **in the test**, and no past reading is judged against it.

## The default profile

A run with no `--test-profile` takes the `default_profile` of `testerkit.yaml`. When that profile runs the sequence and sets a limit of a step, the list shows the profile's numbers under **Low**, **High** and **Unit** in grey italic. You don't type in these cells: selecting one opens the **Limits** tab, which says **set by profile** and its name. Past readings are judged by the profile's limit. The **Limits** tab keeps the step's own entry, struck through, and you can still edit it: a run without the profile is judged by it.

A vector count is the sequence file's own. Where the default profile may sweep a step otherwise, the row and the **Sweep** tab add that the profile changes it.

## Past readings

Under each limit, and on the **History** tab, the panel shows what earlier runs recorded in the step: one mark for each run, drawn taller and in the fail color when it is outside the limit.

**Would fail 3 of the last 240 units** is what the limit in the field would do to the newest run of each serial number; a run with no serial number counts as a unit of its own. A swept step counts each run by its vector with the least room to the limit. Where a step was tried again, only its last attempt counts.

The **History** tab lists up to five units: those that would fail, newest first, else those closest to the limit. Each serial number opens its run. After a change, **saved limit:** gives the number that the limit in the files fails, and a unit that only the new limit fails says **passed before**. With no reading it says **No readings yet. They appear after the first run.**

Some readings are shown and not judged: where the limit has bands, is calculated, is built by the test while it runs or differs between parts, and where the value is only recorded. A reading recorded in another unit than the limit's is converted, drawn and not judged, because a run doesn't convert units. A reading in a unit that doesn't convert is not drawn.

Runs on simulated instruments count like any other. Readings of a renamed step or sequence, and of a measurement whose name has `*` or `?`, are not found.

## Related pages

- [Set a limit](../limits/set-a-limit.md): the same limit in the files.
- [Profiles](../profiles/profiles.md): settings for one situation.
- [Sequence editor](sequence-editor.md): steps and properties.
