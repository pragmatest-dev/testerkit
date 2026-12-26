# Sequences

**URLs:** `/sequences` (list), `/sequences/{id}/edit` (the sequence editor)

A [sequence](../../concepts/execution/sequences.md) is a standalone YAML file under
`sequences/`: the ordered steps of a test, the parameters they share and the limits they
use. The Sequences page lists the sequence files of the project, and a click on a row opens
it in the [editor](#editor--sequencesidedit). The editor changes the same files, so you can
use it or a text editor. **New**, on the list and in the editor, makes a sequence with no
steps. A run reads the file when it starts, and the list rescans the files on every load.

Reach it from the sidebar's **Sequences** entry (CONFIGURATION, between
[Tests](tests.md) and [Profiles](profiles.md)).

The page scans `sequences/` under the directory where `testerkit serve` runs, including
subfolders. Files whose names start with `_` are skipped. If you start the server outside
the project root, the page shows the empty state even though sequence files exist.

## List — `/sequences`

A table with one row per sequence file. A badge in the page header shows the number of
sequences that loaded; the count excludes problem rows. Problem rows (see
[Sequences with problems](#sequences-with-problems)) come first, then the loaded sequences.

| Column | What it shows |
|---|---|
| Name | The sequence id (the YAML file name without `.yaml`, with no folder part) |
| Interface | The id with the `params:` a caller or profile can set and their defaults, e.g. `buck(temp=25, vin=5.0)`. Defaults print as plain values (strings without quotes); a sequence with no params shows as `name()` |
| Steps | The number of top-level steps in the file; a call step (a step that runs another sequence) counts as one |
| Description | The sequence's `description:`, or `—` if unset |

The same rows are served by `GET /api/sequences` and the `testerkit_project` MCP tool
(`action="list"`, `type="sequence"`); each row carries `description` and `step_count`
(the Steps column). The terminal equivalent is `testerkit sequence list`.

### Sequences with problems

A sequence that does not load does not hide the rest of the list. A file becomes a problem
row when it fails to parse or validate, or when two files under `sequences/` share one
name (every copy then gets a row naming the other paths).

The header shows a **⚠ N with problems** chip and the table gains a Status column and a
Problem column. Loaded rows show **OK** in Status. Each broken file gets a row with status
**Error**, the file's name in Name, `—` in the other columns, and the file path plus the
first line of the problem in Problem. The chip toggles `?status=problems`, which shows only
those rows.

The row shows only the first line. For the full message and its fix, run
`testerkit validate sequences/`, or read `problems` in the `GET /api/sequences` response.

### Empty state

When the project has no sequence files, the page shows a card instead of the table:

> No sequences configured.
>
> Press New, or add sequences/&lt;name&gt;.yaml.

The schema is in [Configuration reference → Sequence](../configuration.md#sequence--sequencesidyaml).

## Editor — `/sequences/{id}/edit`

The list shows the steps under **Setup**, **Steps** (**Main** when there is a setup or a
cleanup step) and **Cleanup**; a heading folds its steps away. Each step has a line for each
name it measures, with low, high and unit ([typed in place](#limits)), and shows beside them what else it is set to,
with its number of vectors. Two or more params show as one count, such as `4 params`, and the
tags that do not fit in the column are counted as `+2`; hover over either for the text. A step
with an argument that nothing gives a value says **needs a value**, and **Save** works. On a phone a step with several measurements says how many
there are and how many have no limit. The first line is the whole sequence; when it loops, it
says how often every step runs, such as **repeats × 3**. Picking a
step opens it in the panel. A test, an action, a call step and the whole sequence have
**Params**, **Sweep**, **Properties** and **YAML** (a test or action with no argument to sweep has no
**Sweep**); a test has **Limits** and [**History**](#past-readings) too; a question has **Question** in the place of
**Params**. A
sequence with no step shows **Add the first step** in place of the three headings.

### Adding steps

**+ Add** on a heading, or the **Add to the sequence** column on a wide window, lists what
this project can run:

| Group | What is listed |
|---|---|
| Tests | `test_*` functions, and `test_*` methods of `Test*` classes, in `tests/**/test_*.py` |
| Actions | Other functions of those files that take a fixture or a station role, and those a sequence already runs as an `action:`. The search also finds the rest, except those whose name starts with `_` |
| Sequences | The sequence files of the same folder that load and do not call this one |
| Operator | A question |

The grey text is the first line of the docstring (of the `description:` for a sequence),
and **used** marks what the sequence already runs. The new step is named after what it
runs, with `_2`, `_3` and so on when the name is taken; a test such as `test_3v3_rail`
keeps the whole function name, because a step name starts with no digit. It goes after the
picked step of that section, else at the section's end. In a new file, `setup:` is written
before `steps:` and `cleanup:` after it. A question starts as a confirm with no text,
which holds **Save** until you write it.

### Ordering, renaming and removing

- **Move** a step by the dots at the start of its row, or with the arrows at the top of the
  panel, inside its section or into another. A move is refused, with the reason, when it
  puts a step before one it needs or takes an answer from, or puts into cleanup a step that
  needs another or can stop the run.
- **Rename** a step by typing over its name at the top of the panel.
- **Another test** is picked in the list at the top of Params. Settings that the new
  test or sequence cannot take are dropped, and the note names them.
- **Delete** a step with the button at the top of the panel. It is refused while another
  step takes its answer with `{output:}`. The keyboard focus moves to the row that takes its
  place, and after **Duplicate** to the new row.
- **Tick** several steps to **Duplicate**, **Skip**, **Delete** or set **Retry** on all of
  them at once.

A rename, a delete and another test follow through to every place that names the step, as
one change that **Undo** takes back: `requires:`, `{output:}`, the sequence's
`auto_answers:`, and the `steps:` of each profile that runs the sequence, itself or through
a call. The line under the list names each profile that changed with a rename or a delete, and
every comment it lost.

### Params

A param is one value sent as it is: `[1, 2]` sends the list. A [sweep](#sweep) runs a step once
for each value.

For a test or an action, **Params** has one line for each argument, in the order of the
code; for a call step, one for each param that the called file declares. Fixtures and
station roles are not listed, except an argument that the step sets with `roles:`. A grey
`default …` is what holds without a value, **needed** marks an argument that nothing gives a
value (it does not stop **Save**), and **↺ default** takes the value out of the file, as
emptying the field does. **sweep ›** beside an argument sweeps it. An argument that is swept says
**swept ›**, which opens its sweep, and has no value. An argument that the default profile gives says **set by profile** and the profile's name.

| You type | The test gets |
|---|---|
| `12`, `-3.5`, `1e3` | a number |
| `007`, `0123` | the text: a number with a leading zero is a code |
| `true`, `false` | true or false |
| `[1, 2]` | the list |
| `ttyUSB0` | the text |
| `"12"`, `"vin"` | the text between the quotes |
| `vin`, when the sequence has a param `vin` | the value of that param (the file gets `{param: vin}`) |
| `answer of ask_threshold`, when an earlier step is that question | what it was answered (the file gets `{output: ask_threshold}`) |

`1, 2` is refused: write `[1, 2]`. So is `{…}`: put quotes around it to send it as text.
A value of another type than the default is a problem with the message of
`testerkit validate`, and holds **Save**. While a field has the focus, it lists the sequence's
params and the answers of the earlier questions: tap or click one, or pick it with the arrow
keys and **Enter**. Typing over the value replaces it.

On the **Whole sequence** line, **Params** lists the sequence's own params, each with the
steps that use it. **+ Add a param** takes a name and offers the arguments of the steps. A
param named after an argument with a default starts with that value; any other is written
once you type its value. A step uses the param when you type its name in the step's field, or pick it there.
**Remove** is refused while anything uses the param.

### Sweep

A sweep runs a step once for each value of a parameter. **Sweep** lists the loops from the
outermost and slowest down to the fastest: **for each** starts a loop, and **with** names a
parameter that changes together with it. Beside each loop are a drawing of its values in run
order and its number of values. The line above gives the step's vectors, per pass and in all
when the whole sequence repeats.

| To | Do |
|---|---|
| Sweep a parameter | Press its name under **Sweep** or **Add a loop**. It gets a loop inside the others, holding the value it had. A fixed value of the step is removed from the file, and the note says which |
| Change two together | Pick one and, at **changes**, press **with** and the other. Their lists need the same number of values |
| Give one its own loop again | Press **separately** |
| Change the order of the loops | **Move this loop out** and **Move this loop in** |
| Stop sweeping | The button with the bin beside the name. A parameter left with no value says **needed** on **Params** |

The values of the picked name are given in one of four ways:

| Way | Fields |
|---|---|
| **List** | the values with commas between them, numbers or text. A row or a column copied from a spreadsheet can be pasted |
| **Linear** | **Start**, **Stop**, and **Step** or **Count** |
| **Log** | **Start**, **Stop**, **Count** |
| **Repeat** | **Value**, **Times** |

Under the fields the values that come out are drawn and written; a long run of values shows
the first 30. Changing the way keeps the start, stop and count that still apply, and the note
says what was dropped. There is no upper limit on the number of values.

What cannot run is said with the message of `testerkit validate` and holds **Save**: an empty
list, names that change together with lists of different length, a step that does not land on
the stop (buttons offer the step or the stop that would), a name that the test does not have.
A `{param:}` or `{output:}` value in the file is shown and kept as written.

A step that states no `sweeps:` shows the loops of its test code, if it has any. A change
writes the step's own `sweeps:`, which replace them. Loops that the code makes with
`pytest.mark.parametrize` are not changed here.

On the **Whole sequence** line, **Sweep** loops over the sequence's params: every step runs
again for each value, and the tab says how many times. A param that is not declared yet is
declared with the first value. A param that no step uses is pointed out, since looping over it
changes nothing.

### Question

The first field is the text the operator is asked; a `{name}` in it is filled from the
step's params and sweeps. Under it you pick the kind of answer:

| Kind | What else you set |
|---|---|
| **Confirm** | nothing: there is no answer to judge |
| **Choose** | **Choices**, typed with commas between them, in the order the operator sees them; a choice written twice is kept once. **Judge it?** and the **Right answer**, one of the choices |
| **Number** | **Unit**. **Judge it?** and **Low**, **High** or both |
| **Text** | nothing: the answer is recorded. A right answer written in the file is shown |

Changing the kind drops what the new kind cannot have; the note names it, and **Undo**
brings it back. A choice such as `off`, `yes` or `007` stays text. A limit that these
fields cannot hold, such as a nominal with a tolerance, a `characteristic:` or `NE`, shows
**Judged by the limit in the file.** or the answer itself, and is edited in the file, as
are the stand-in answer (`auto_answer:`) and the timeout.

A question with no text, a choice question with no choices, and a judged question with no
right answer or no limit are problems and hold **Save**. So is a `low` above `high`, and
a stand-in answer that no longer fits the question.

### Properties

| Picked | What you set in Properties |
|---|---|
| A step | Needs (earlier steps only), on fail, on error, retry, timeout per vector, connections, skip reason, description. A step offers only what its kind takes: a cleanup step has no needs, on fail or on error; a call or a question has no retry, timeout or connections. |
| The whole sequence | Name, description, on fail, on error, retry and timeout for every step that does not set its own, instrument roles, and the roles reserved for the whole sequence. |

Choosing **default** takes the setting out of the file and names the value then in force.
Connections are offered from the project's fixtures, and roles from its stations. What the
file states and the panel has no field for is listed under **Also in the file**.

### Limits

In the list, **Measures**, **Low**, **High** and **Unit** are typed in place: **Tab** goes
right, **Enter** goes to the same cell of the next line, and an emptied cell is `none`. A
name the test itself records is not typed over; a name you added is.

A block of low, high and unit copied from a spreadsheet can be pasted on a cell. It fills
that line and the lines below it, over several steps, and one **Undo** takes it back. A
value that is not a number, an unknown unit or too many columns refuses the whole block and
names the cell. A line that takes no typed limit (set in the call, recorded and not judged, written
in a form the cells cannot hold) is left as it is, and the note names it.

The **Limits** tab of a test has a block for each measurement. Its dropdown says how the
limit is written:

| Form | What you set | What the file gets |
|---|---|---|
| **From the part** | A spec of the project's parts | `characteristic:`, no numbers |
| **Low, high** | Low, high, unit | `low`, `high`, `unit` |
| **Nominal ±** | Nominal, percent, unit | `nominal`, `tolerance_pct`, `unit` |
| **Only record** | nothing | `name: null`: recorded, not judged |

A nominal and its tolerance are written once both are filled in. A form or an added
measurement that has no numbers yet is kept by the page only, and is gone when the page is
loaded again; until it has a number, **not written yet** stands beside its name. A written `tolerance_abs` is shown and kept. Bands, a comparator, a
guardband and a `{param:}` value show as text, with the YAML in the panel, and are edited
in the file.

**+ Add a measurement** takes any name. It suggests the names that past results hold for
the step and the test does not have; they are read in the background. A name found in
neither gets a note, with a near name when there is one, and **Save** still works. Where
the test builds names while it runs, the note says that it cannot be sure.

A limit is stated whole. Typing over one that comes from the test's marker, the whole
sequence or the part writes the step's own limit, with the other side and the unit, and
the note says so. **↺** removes the step's own limit; the panel shows what then holds. An
emptied cell is refused when it would bring another limit back. One side of a limit from
the part or from a nominal cannot be emptied, typed or pasted: change its form in the panel.
Under the step's own limit the panel strikes through the limits it replaces, unless the one
just below gives the same.

Blue numbers and words come from the part, also where the step names the spec itself; black
numbers are stated by the step. A sequence names no part, so numbers are shown only when
every part with that spec gives the same; otherwise the line says **from the part** and
the panel lists each part. Grey italic numbers are a limit of the whole sequence or of the
test's own marker. A measurement without a limit has empty cells: it is recorded and not
judged, unless the run's phase requires limits, and **Save** works. A limit written
`name: null`, and a name that the test only records with `measure()`, say
**recorded, not judged**, and the panel says why. A limit on a measured name is never judged. A limit the test hands to the call
(`verify(name, value, limit=...)`) wins over every other, the step's own included: its
cells are not typed in, and the panel says where to change it.

The page reads a test's markers without running it. When it cannot read all of them, for
example because their values are built in the code, a measurement that no file sets a limit
for says **in the test**, and no past reading is judged against it. You can still give the
step a limit of its own.

A sequence, profile or other file that changes outside the page is handled as on every
[editor page](parts.md#editor--partsidedit).

A `low` above `high` is written, marks both fields and holds **Save**. On a narrow window
the limits are edited in the panel, and the list shows a summary.

### The default profile

A run with no `--test-profile` takes the `default_profile` of `testerkit.yaml`. When that
profile runs the sequence and sets a limit of a step, the row, the **Limits** tab and the past
readings show the profile's limit with **set by profile** and its name. The **Limits** tab
keeps the step's own entry, struck through, and you can still edit it: a run without the
profile is judged by it.

A vector count is the sequence file's own. Where the default profile may sweep a step
otherwise, the row and the **Sweep** tab add **profile dev changes this**, with the profile's
name. `testerkit validate` counts the file's sweeps too.

### Past readings

Under each limit on the **Limits** tab, and on the **History** tab, the panel shows what earlier
runs of this sequence recorded in the step: one mark for each run on a strip, a mark outside
the limit drawn taller and in the fail colour. A step or measurement with no past reading shows
no number. The History tab then says **No readings yet. They appear after the first run.**

**Would fail 3 of the last 240 units** is what the limit in the field would do to the newest run
of each serial number; a run that names no serial number counts as a unit of its own. It
follows the limit when you leave the field or press **Enter**. A swept step counts each run by
its vector with the least room to the limit. Where a step or vector was tried again, only its
last attempt that recorded the measurement counts, on the strip too. The line on the Limits tab opens History.

The History tab lists up to five units: those that would fail, newest first, else those closest
to the limit. Each serial number opens its run in [Results](results/detail.md). After a change,
**saved limit:** gives the number that the limit in the files fails, and a unit that only the
new limit fails says **passed before**.

Some readings are shown and not judged: where the limit has bands, is calculated, is set in the
call or differs between parts, and where the value is only recorded. The History tab gives their
range.

A run compares the number a test records and does not convert units. A reading recorded in
another unit than the limit's is therefore drawn, converted to the limit's unit, and not judged:
it counts in neither **Would fail** nor **Would pass**, and a line says how many, as in
**3 units recorded in mV are not judged**. When every unit is in another unit there is no
verdict. A reading in a unit that does not convert, such as amperes for volts, is not drawn.
Against a limit with no unit, the recorded number is judged. Runs on simulated instruments count like any other. The readings are read in the
background when you open a step, and again when a run ends. When there are too many to read,
the panel says **too many readings to show here**, and when they cannot be read,
**Past results cannot be read.** Readings of a renamed step or sequence, and of a measurement
whose name has `*` or `?`, are not found.

**Skipping.** A text under **Skip reason** skips the step and records the text; `true`
skips it with no reason. An empty field runs the step.

**Vectors and notes.** The counts and notes are those of `testerkit validate` over your
unsaved changes. A count is greyed while it is being worked out. While the file has a
problem, a swept step says that it is counted once the problem is corrected, and a step
whose code cannot be read in full says that its count is not known. A warning is a note on
its step and does not stop **Save**; a problem does.

**Saving**, undo, unsaved changes and comments work as in the
[part editor](parts.md#editor--partsidedit). Renaming the file is refused while a profile,
a call step of another sequence or `default_sequence` names it.

## See also

- [Configuration reference → Sequence](../configuration.md#sequence--sequencesidyaml) —
  every field in a sequence file
- [How-to → Sequences](../../how-to/execution/sequences.md) — write, run and inspect a
  sequence
- [Concepts → Sequences](../../concepts/execution/sequences.md) — steps, call steps and
  what a run records
- [CLI reference](../cli.md) — `testerkit sequence list` and `show`
- [Profiles](profiles.md) — a profile's `sequence:` picks the sequence it runs
- [Launch Test](launch.md) — where a sequence is chosen for a run
- [Tests](tests.md) — the test files that sequence steps point at
