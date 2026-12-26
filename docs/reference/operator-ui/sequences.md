# Sequences

**URLs:** `/sequences` (list), `/sequences/{id}/edit` (the sequence editor)

A [sequence](../../concepts/execution/sequences.md) is a standalone YAML file under
`sequences/`: the ordered steps of a test, the parameters they share and the limits they
use. The Sequences page lists the sequence files of the project, and a click on a row opens
it in the [editor](#editor--sequencesidedit). The editor changes the same files, so you can
use it or a text editor. A run reads the file when it starts, and the list rescans the
files on every load.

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
> Add a sequence file under sequences/&lt;name&gt;.yaml. See the sequences reference for the schema.

The schema is in [Configuration reference → Sequence](../configuration.md#sequence--sequencesidyaml).

## Editor — `/sequences/{id}/edit`

The list shows the steps under **Setup**, **Steps** (**Main** when there is a setup or a
cleanup) and **Cleanup**; a heading folds its steps away. Each step has a line for each
name it measures, with low, high and unit, and shows beside them what else it is set to,
with its number of vectors. On a phone a step with several measurements says how many
there are and how many have no limit. The first line is the whole sequence. Picking a
step opens it in the panel, which has **Properties** and **YAML**.

| Picked | What you set in Properties |
|---|---|
| A step | Needs (earlier steps only), on fail, on error, retry, timeout per vector, connections, skip reason, description. A step offers only what its kind takes: a cleanup step has no needs, on fail or on error; a call or a question has no retry, timeout or connections. |
| The whole sequence | Name, description, on fail, on error, retry and timeout for every step that does not set its own, instrument roles, and the roles reserved for the whole sequence. |

Choosing **default** takes the setting out of the file and names the value then in force.
Connections are offered from the project's fixtures, and roles from its stations. What the
file states and the panel has no field for is listed under **Also in the file**.

The editor shows measurements, limits, parameters, sweeps and questions without changing
them, and it does not add, move or delete steps: edit the file for those.

**Limits.** Blue numbers come from the part. A sequence names no part, so numbers are shown
only when every part with that spec gives the same; otherwise the line says **from the
part** and the panel lists each part. Grey numbers are a limit of the whole sequence or of
the test's own marker, and the panel says which. Where only one side of a limit is set,
the other says **none**. A measurement without a limit has empty cells: it is recorded and
not judged, unless the run's phase requires limits. A limit written `null` says
**recorded, not judged**.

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
