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
name it measures, with low, high and unit, and shows beside them what else it is set to,
with its number of vectors. On a phone a step with several measurements says how many
there are and how many have no limit. The first line is the whole sequence. Picking a
step opens it in the panel, which has **Properties** and **YAML**. A sequence with no step
shows **Add the first step** in place of the three headings.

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
before `steps:` and `cleanup:` after it. A question starts as a confirm with an empty
message: write the message in the file before you run it.

### Ordering, renaming and removing

- **Move** a step by the dots at the start of its row, or with the arrows at the top of the
  panel, inside its section or into another. A move is refused, with the reason, when it
  puts a step before one it needs or takes an answer from, or puts into cleanup a step that
  needs another or can stop the run.
- **Rename** a step by typing over its name at the top of the panel.
- **Another test** is picked in the list at the top of Properties. Settings that the new
  test or sequence cannot take are dropped, and the note names them.
- **Delete** a step with the button at the top of the panel. It is refused while another
  step takes its answer with `{output:}`.
- **Tick** several steps to **Duplicate**, **Skip**, **Delete** or set **Retry** on all of
  them at once.

A rename, a delete and another test follow through to every place that names the step, as
one change that **Undo** takes back: `requires:`, `{output:}`, the sequence's
`auto_answers:`, and the `steps:` of each profile that runs the sequence, itself or through
a call.

### Properties

| Picked | What you set in Properties |
|---|---|
| A step | Needs (earlier steps only), on fail, on error, retry, timeout per vector, connections, skip reason, description. A step offers only what its kind takes: a cleanup step has no needs, on fail or on error; a call or a question has no retry, timeout or connections. |
| The whole sequence | Name, description, on fail, on error, retry and timeout for every step that does not set its own, instrument roles, and the roles reserved for the whole sequence. |

Choosing **default** takes the setting out of the file and names the value then in force.
Connections are offered from the project's fixtures, and roles from its stations. What the
file states and the panel has no field for is listed under **Also in the file**.

The editor shows measurements, limits, parameters, sweeps and the text of questions without
changing them: edit the file for those.

**Limits.** Blue numbers come from the part. A sequence names no part, so numbers are shown
only when every part with that spec gives the same; otherwise the line says **from the
part** and the panel lists each part. Grey numbers are a limit of the whole sequence or of
the test's own marker, and the panel says which. Where only one side of a limit is set,
the other says **none**. A measurement without a limit has empty cells: it is recorded and
not judged, unless the run's phase requires limits. A limit written `null` says
**recorded, not judged**, and so does a name that the test only records with `measure()`,
also where a limit is set for it. A limit the test hands to the call
(`verify(name, value, limit=...)`) wins over every other, the step's own included: the line
says **in the test**, with the numbers when the test writes them out.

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
