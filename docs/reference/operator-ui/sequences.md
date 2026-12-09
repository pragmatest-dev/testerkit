# Sequences

**URL:** `/sequences`

A [sequence](../../concepts/execution/sequences.md) is a standalone YAML file under
`sequences/`: the ordered steps of a test, the parameters they share and the limits they
use. The Sequences page lists the sequence files of the project. It is read-only and has no
detail page: rows are not clickable. To change a sequence, edit its YAML file; the run
reads the file when it starts, and the page rescans the files on every load.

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
