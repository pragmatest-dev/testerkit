# Run configuration file

Every field of `run_config.json`, the file that TesterKit saves with each `pytest` run. [Run configuration](../data/run-configuration.md) explains what it is for. It is in the project's [data directory](../data/data-directory.md), at `files/<date>/<session>/run_config.json`.

This is the file of a run with [mock](../stations/mocks.md) instruments, with some sections left out and the hashes shortened:

```json
{
  "sections": [
    {
      "kind": "project",
      "name": "power-board",
      "source": "committed",
      "path": "testerkit.yaml",
      "content_hash": "c9be2092..."
    },
    {
      "kind": "sequence",
      "name": "obs",
      "source": "modified",
      "path": "sequences/obs.yaml",
      "content_hash": "b759983a..."
    }
  ],
  "env_launch": [],
  "overrides": [
    {"name": "--sequence", "value": "obs"},
    {"name": "--mock-instruments", "value": "true"},
    {"name": "--no-mock-instruments", "value": "true"}
  ],
  "phase": {"requested": null, "phase": "development", "reasons": []},
  "derived_from_run_id": null
}
```

`derived_from_run_id` is meant for the ID of the run this one was started from. TesterKit writes `null`.

## Sections

One entry for each definition the run used:

| Field | What it holds |
|---|---|
| `kind` | `project`, `profile`, `station`, `part`, `fixture`, `instrument` or `sequence` |
| `name` | its ID, which is the file name without `.yaml`; a fixed name for `inline`; for the project, the `name` in `testerkit.yaml` |
| `source` | `committed`, `modified`, `inline` or `unknown`, [compared with git](../data/run-configuration.md#sections) |
| `path` | the file, from the project folder, or the full path of one outside it; `null` for `inline` |
| `content_hash` | a checksum of the settings in it (SHA-256); a changed comment gives the same one |

A definition with a [base](../configuration/base-definitions.md) is `committed` only if the base is too.

## Launch settings

`env_launch` lists the [environment variables](environment-variables.md) that were set and choose or change the configuration, each with `name` and `value`:

- `TESTERKIT_USE_AUTO_ANSWERS`
- `TESTERKIT_FIXTURE_SERIAL`
- `TESTERKIT_MOCK_INSTRUMENTS`
- `TESTERKIT_TEST_PHASE`
- `TESTERKIT_TEST_PROFILE`
- `TESTERKIT_UUT_PART_NUMBER`
- `TESTERKIT_UUT_REVISION`

## Overrides

`overrides` lists the [options of the `pytest` command](pytest-options.md) that do the same, each with `name` and `value`. An option without a value has `true`.

| Choice | Options |
|---|---|
| station | `--station`, `--station-serial` |
| part | `--uut-part-number`, `--uut-revision` |
| test fixture | `--fixture`, `--fixture-serial` |
| sequence | `--sequence`, `--no-sequence` |
| profile and phase | `--test-profile`, `--no-test-profile`, `--test-phase` |
| mock instruments | `--mock-instruments`, `--no-mock-instruments` |
| prompts | `--use-auto-answers` |

**With `--mock-instruments`, both mock options are listed,** as in the file above, although only one was given. `mock_instruments: true` in `testerkit.yaml` isn't listed here.

## Phase

| Field | What it holds |
|---|---|
| `requested` | the [phase](../profiles/phases.md) you asked for, or `null` |
| `phase` | the phase the run is saved in |
| `reasons` | empty; older versions of TesterKit wrote here why the two differ |

They differ for a [rehearsal](../profiles/rehearsals.md), a run that is held to the policies of a phase but saved as `development`.
