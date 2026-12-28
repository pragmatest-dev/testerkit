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

A nominal and its tolerance are written once both are filled in. A form or measurement with no numbers yet is kept by the page only, says **not written yet**, and is gone when the page is loaded again. A written `tolerance_abs` is kept. Where the parts give a characteristic different units, such as `V` and `mV`, a change that takes the link to the part away is not written until you choose the unit the numbers are in; the **Unit** field is marked and the panel says why. A unit chosen before the numbers is kept by the page and written with them. Bands, a comparator, a guardband and a `{param:}` value show as text and are edited in the file.

**+ Add a measurement** takes any name and suggests the names that past results hold for the step. A name found neither in the test nor in past results gets a note with a near name when there is one, and **Save** works.

A limit is stated whole. Typing over one that comes from the test's code, the whole sequence or the part writes the step's own limit, with the other side and the unit. **↺** removes the step's own limit, and the panel shows what then holds. An emptied cell is refused when it would bring another limit back. Under the step's own limit, the panel strikes through the limits it replaces.

A `low` above `high` is written, marks both fields and holds **Save**.

## Colors

- **Blue** numbers come from the part. A sequence names no part, so they are shown only when every part with that spec gives the same; otherwise the line says **from the part** and the panel lists each part.
- **Black** numbers are stated by the step.
- **Grey italic** numbers are a limit of the whole sequence, or of the test's code. On a profile's tab, a value that the profile changes is bold.

Empty cells mean that nothing sets a limit: the reading is recorded and not judged, unless the run's phase requires limits. A limit written `name: null`, and a name that the test only records with `measure`, say **recorded, not judged**. A limit that the test hands to the call, `verify(..., limit=...)`, is a default: it shows in grey italic where the step, the sequence and the default profile set none, and a typed limit replaces it. When the test builds that limit while it runs, the line says **in the test**; choose a form on the **Limits** tab to replace it.

The page reads a test's markers without running it. When it can't read all of them, a measurement that no file sets a limit for says **in the test**, and no past reading is judged against it.

## Limits of a profile

The list and the **Limits** tab of the **Sequence** tab show the limits of the sequence file, also where a profile sets another. A step whose limit the `default_profile` of `testerkit.yaml` changes says **Own limit:** and the profile's name, because a run with no `--test-profile` is judged by that limit.

On a [profile's tab](profile-editor.md), limits are typed and pasted as described above, and are written to the profile's file. A cell that the profile changes is bold, with the sequence's value struck through above it. Typing the sequence's value takes the limit out of the profile.

The **Limits** tab lists what states the limit, the one that is used first and the others struck through: the profile, this step, the whole sequence, the test code and the part. **↺** beside the measurement's name takes the profile's limit out.

A limit that the test hands to the call is a default under a profile too: the profile's replaces it, and the list shows the call's struck through as **the call**. A limit for a name that the test only records says **no effect: recorded with measure()**.

Past readings are judged by the limit of the profile. Where the sequence has another one, the line also says how many units would fail that: **Would fail 3 of the last 240 units, 1 with the sequence's limit**, **Would pass all of the last 240 units; 2 would fail the sequence's limit**, or, where none fails either limit, **Would pass all of the last 240 units, also with the sequence's limit**.

## Past readings

Under each limit, and on the **History** tab, the panel shows what earlier runs recorded in the step: one mark for each run, drawn taller and in the fail color when it is outside the limit.

**Would fail 3 of the last 240 units** is what the limit in the field would do to the newest run of each serial number; a run with no serial number counts as a unit of its own. A swept step counts each run by its vector with the least room to the limit. Where a step was tried again, only its last attempt counts.

The **History** tab lists up to five units: those that would fail, newest first, else those closest to the limit. Each serial number opens its run. After a change, **saved limit:** gives the number that the limit in the files fails, and a unit that only the new limit fails says **passed before**. On a profile's tab the comparison is with the sequence: **the sequence's limit:** and **passes the sequence**. With no reading it says **No readings yet. They appear after the first run.**

Some readings are shown and not judged: where the limit has bands, is calculated, is built by the test while it runs or differs between parts, and where the value is only recorded. A reading recorded in another unit than the limit's, such as 3300 mV under a limit in V, is converted, drawn and judged as a run does it. A reading in a unit that doesn't convert, such as A under a limit in V, is not drawn and not judged, and the line under the strip counts its units.

Runs on simulated instruments count like any other. Readings of a renamed step or sequence, and of a measurement whose name has `*` or `?`, are not found.

## Related pages

- [Set a limit](../limits/set-a-limit.md): the same limit in the files.
- [Profiles](../profiles/profiles.md): settings for one situation.
- [Sequence editor](sequence-editor.md): steps and properties.
