# Run configuration

The run configuration is a file, `run_config.json`, that TesterKit saves with each `pytest` run. It names the files and settings the run was made with, such as the [station file](../stations/stations.md) and the option `--test-profile production`.

A YAML file can change after the run. The saved configuration has a fingerprint of the content each file had, and TesterKit [keeps that content](#sections) separately.

The [Configuration tab](../operator-ui/run-page.md#configuration-tab) of a run compares it with git.

## Saved configuration

This is part of the configuration of a production run. The project checks the 3.3 V rail of a board:

```json
{
  "sections": [
    {
      "kind": "station",
      "name": "bench_01",
      "source": "committed",
      "path": "stations/bench_01.yaml",
      "content_hash": "a54d3d6f..."
    }
  ],
  "env_launch": [],
  "overrides": [
    {"name": "--station-serial-number", "value": "BENCH-01-A"},
    {"name": "--fixture-serial-number", "value": "FX-01"},
    {"name": "--test-profile", "value": "production"}
  ],
  "phase": {"requested": "production", "phase": "production"}
}
```

The hash is shortened here, and some fields and the other sections are left out. The file is in the [files store](files.md), in the folder of the run's [session](sessions.md). The [Files screen](../operator-ui/files.md) lists it too.

## Sections

A section stands for one definition the run used. The run above has these:

| `kind` | `name` | `path` |
|---|---|---|
| `project` | `buck-tests` | `testerkit.yaml` |
| `profile` | `production` | `profiles/production.yaml` |
| `station` | `bench_01` | `stations/bench_01.yaml` |
| `part` | `buck_3v3` | `parts/buck_3v3.yaml` |
| `fixture` | `buck_3v3_bench` | `fixtures/buck_3v3_bench.yaml` |
| `instrument` | `bench_dmm` | `instruments/bench_dmm.yaml` |
| `instrument` | `bench_psu` | `instruments/bench_psu.yaml` |
| `sequence` | `rail` | `sequences/rail.yaml` |

A run without a sequence has no `sequence` section, and so on.

`source` compares the file with git:

- `committed`: it is the same as in the last commit of the repository that contains the file, which can be a git submodule.
- `modified`: it is different, or git doesn't track it.
- `unknown`: the project is not in git, or git did not answer.
- `inline`: the launch passed the content itself, without a file.

`content_hash` is a fingerprint of the settings in the file: the same settings give the same hash, also when a comment differs. TesterKit saves the content under that name in `files/_sections/` in the [data directory](data-directory.md), once for all runs that used it.

The sections don't contain your test code. A limit written in a test, with a marker, is part of that code. The run's [git commit](traceability.md#code-version) says which code ran.

## Launch settings

`overrides` lists the options of the `pytest` command that choose or change the configuration, such as `--station-definition`, `--test-profile` or `--mock-instruments`. `env_launch` lists the environment variables that do the same, such as `TESTERKIT_MOCK_INSTRUMENTS`. [Run configuration file](../reference/run-config-file.md) has both lists.

The serial number of the unit and the operator are not here. They are saved in the run itself.

TesterKit takes these secrets out of the configuration before it saves it:

- **By name:** the value of a setting whose name has a word such as `password`, `token`, `secret`, `credential` or `api_key` in it, under `params`, `mock_config`, `connections` and `auto_answers`. `[redacted]` is saved in its place.
- **By form:** a text with a bearer token, a GitHub token or a private key in it, in the same places and in the launch settings. It is also saved as `[redacted]`.
- **In an address:** the user and the password, as in `tcp://user:password@host`, in every setting. `REDACTED` is saved in their place.

Every other value is saved as it is.

## Phase settings

A [phase](../profiles/phases.md) is the stage of testing the product is in, such as production. The `project` section holds each phase of the project with all its [policies](../profiles/policies.md), the rules a run of that phase must follow. Policies you didn't write are saved with their default.

`phase` has the phase you asked for and the phase the run is saved in. A [rehearsal](../profiles/rehearsals.md), a run that doesn't count, is saved in the phase you asked for, so both are `production`. The run's column `run_rehearsal` marks it.

A run is in `development` unless its [profile](../profiles/profiles.md), `--test-phase` or the environment variable `TESTERKIT_TEST_PHASE` names another phase. [Mock](../stations/mocks.md) instruments or uncommitted code don't move a run to `development`: by default, the other phases refuse to start it.

## Configuration comparison

Each run also saves `config_hash`, a fingerprint of its whole configuration. Two runs with the same `config_hash` had the same definitions, launch settings and phase. In the example project, the production runs of SN001 and SN002 have the same hash. A run with mock instruments has another one.

When the hashes differ, compare the sections: one with another `content_hash` is a definition that changed. If all are the same, compare `source`, `overrides`, `env_launch` and `phase`.

[Pruning old files](manage-data.md#pruning) deletes `run_config.json` even if you keep the run. The `config_hash` stays in the run, and the content stays in `files/_sections/`.

## Related pages

- [Traceability](traceability.md): what a run says about the unit, the bench and the code.
- [Trace a limit](../limits/trace-a-limit.md): find where a limit came from.
- [Compare two runs](../analysis/compare-runs.md): see what changed between them.
- [Run configuration file](../reference/run-config-file.md): every field.
