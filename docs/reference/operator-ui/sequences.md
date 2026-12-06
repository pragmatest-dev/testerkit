# Sequences

**URL:** `/sequences` (list)

Reached from the sidebar's **Sequences** entry (CONFIGURATION, between Tests and Profiles).

A sequence is a standalone file in `sequences/*.yaml`: the ordered steps of a test, the
parameters they share and the limits they use. The Sequences page lists the sequence files
of the project. Sequences are config-only: they exist in YAML and are read when a run starts.

## List — `/sequences`

A table with one row per sequence file. A badge in the page header shows the number of
sequences that loaded; problem rows are not counted.

| Column | What it shows |
|---|---|
| Name | The sequence id (the YAML file name without `.yaml`) |
| Interface | The id with its `params:` and their defaults, e.g. `buck(temp=25, vin=5.0)` |
| Steps | The number of top-level steps in the file; a call step counts as one |
| Description | The sequence's `description:`, or `—` if unset |

The same rows are served by `GET /api/sequences` and the `testerkit_project` MCP tool
(`action="list"`, `type="sequence"`); each row carries `description` and `step_count`.

### Sequences with problems

A sequence that does not load does not hide the rest of the list. The header shows a
**⚠ N with problems** chip, the table gains a Status column and a Problem column, and each
broken file gets a row with status `error`, `—` in the other columns, and the file path
plus the first line of the problem. The chip toggles `?status=problems`, which shows only
those rows.

### Empty state

When the project has no sequence files, the table is replaced with a card:

> No sequences configured.
>
> Add a sequence file under sequences/<name>.yaml.
> See the sequences reference for the schema.
