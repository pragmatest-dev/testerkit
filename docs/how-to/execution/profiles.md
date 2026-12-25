# Profiles — Run Settings per Scenario

A **profile** is one file under `profiles/` that says how a run of a
[sequence](sequences.md) differs for one scenario: development on a laptop,
production on the line, characterization on the bench. You pick one by name per
run. The test code and the sequence stay the same; the profile holds only what
changes.

The file's stem is the profile's name: `profiles/production.yaml` is
`production`.

## Create and run a profile

1. Add `profiles/production.yaml`:

   ```yaml
   # profiles/production.yaml
   test_phase: production
   sequence: buck
   stations: [bench_01]
   fixture: buck_3v3_bench
   steps:
     rail:
       limits:
         v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
   ```

2. Run it by name:

   ```bash
   pytest --test-profile production
   ```

The report header names the choice:

```cli
profile:  production   (--test-profile)
sequence:  buck   (from profile production)
```

Bare `pytest` runs on `default_profile` from `testerkit.yaml`. When profile
files exist and `default_profile` is not set, bare `pytest` runs with no profile
and the header prints a tip:

```cli
testerkit: no profile (available: characterization, production — use --test-profile <name>)
```

A profile name that matches no file stops the run, whether it came from `--test-profile` or `default_profile` (a project with no profile files ignores `default_profile`): `Unknown --test-profile='prod'; known profiles: characterization, production`.

A project with no profile files prints nothing about profiles.
`--no-test-profile` runs with no profile and prints no tip. If `TESTERKIT_TEST_PROFILE` is set, the variable still selects its profile.

## What a profile holds

| Key                | Meaning |
|--------------------|---------|
| `description`      | Free text; `profile show` and the JSON views carry it. |
| `test_phase`       | The run's phase; the conventional values are `development`, `validation`, `characterization` and `production`. Any other text is accepted and given the same built-in requirements as every phase except `development`. |
| `sequence`         | The sequence this profile runs. `--sequence` naming a different one is an error. |
| `params`           | The sequence's parameters, set for this profile (needs `sequence`). |
| `roles`            | The sequence's role names mapped to the station's (needs `sequence`). |
| `steps`            | Overrides, keyed by step path (see below). |
| `fixture`          | The fixture id for this scenario. `--fixture` wins over it. |
| `stations`         | The station ids this profile accepts. A station outside the list stops the run at start, unless it builds on a listed one with `base:`; omit the key to accept any. |
| `mock_instruments` | `true` or `false`: whether the run mocks instruments. |
| `auto_confirm`     | `true`: prompts are answered with their configured stand-ins. |
| `on_fail`          | The run's default for a step with no `on_fail` of its own (sequence runs only). |

Any other key is an error that names the key; a key that used to exist also says where it moved. A profile does
not extend another one: a setting every scenario shares goes in the sequence.
A profile does not select tests or set pytest options: pass `-k`, `-m`, `-n`,
`-x` and `--junitxml` on the command line, and put project-wide options in
`pytest.ini` or `pyproject.toml`.

## Step overrides

`steps:` is keyed by the step's path: its `name` in the sequence, or
`call/child` for a step inside a [call step](../../concepts/execution/sequences.md). An entry changes only the fields it
writes:

- `limits`, `params`, `prompts` and `auto_answers` merge by name. A limit
  entry replaces that limit whole, and `v_rail: null` removes it.
- Every other field (`sweeps`, `mocks`, `retry`, `marks`, ...) replaces the
  step's value whole.
- `skip: true` or `skip: "<reason>"` skips the step; its row says `skipped by profile <name>[: <reason>]`. `skip: false` runs a step the sequence skips, and lifts a `@pytest.mark.skip` on the test function itself. A step that requires a skipped step is skipped too (`requires 'rail_a', which was skipped`); `testerkit validate` and the profile page list those steps with their cause. A skipped call skips every step inside it, so a step the profile un-skips inside a skipped call does not run, and the profile page says why (`skipped by <layer> <name>[: <reason>] (call <call>)`). It is not an error: to run the step, un-skip the call.

The profile is the last layer: **code < sequence < step < profile**.

A key that names no step of the full sequence is an error at start-up that
lists the steps it could have meant. A key that names a real step the run
narrowed away with `-k`, `-m` or a test path is silent.

A profile's `on_fail:` replaces the sequence's default for the run, and a step
that sets its own `on_fail` keeps it.

### A profile without a sequence

A profile that names no sequence still takes `steps:`. Each key then names a
discovered test: its name (`test_rail`), `Class/method`, or a pytest node id
(`tests/test_rail.py::test_rail`). A name that matches several tests, or a key
that matches no test anywhere in the project, stops the run. A test path, `-k` or
`-m` that leaves a test out of this run does not count against its key. A
plain test takes the marker fields (`limits`, `sweeps`, `mocks`, `retry`,
`prompts`, `characteristics`, `connections`, `marks`) and `skip`. A skipped plain test is reported by pytest as skipped and recorded as SKIPPED with `skipped by profile <name>[: <reason>]`.

`null` removes a limit or prompt the test sets in code. A measurement whose
limit is removed is still recorded, with no pass/fail judgment:

```yaml
# profiles/bench_quick.yaml
steps:
  test_rail:
    limits:
      v_out: null
```

A profile with `steps:` and no `sequence:` is for the plain pytest run, so
`default_sequence` ([configuration reference](../../reference/configuration.md)) gives way while it is selected: the run is a plain pytest run,
as with `--no-sequence` ([configuration reference](../../reference/configuration.md)). Selecting it together with `--sequence` stops the run
with an error naming both:

```cli
profile `bench_quick` sets steps for the plain pytest run; sequence `rail` was selected with `--sequence`. Drop one.
```

## Phase, mocks and auto-confirm

A **phase** is the stage a product's testing is in; a [**sequence**](sequences.md) is the steps that run. A production line with an in-circuit test and a functional test has one phase and two sequences:

```bash
pytest --test-phase=production --sequence=ict
pytest --test-phase=production --sequence=fct
```

A unit counts as passed in `production` only if it passed both, and yield can be read per sequence. FCT can be a phase too, with its own rules and its own yield.

The run's phase is, in order: the profile's `test_phase`, then `--test-phase` or
`TESTERKIT_TEST_PHASE`, then `development`. A profile with a `test_phase` and a
flag naming a different phase is an error.

The run is recorded in that phase or does not start. Outside `development`, a run with mock instruments or auto-confirm on, or one that does not meet the phase's [requirements](../../reference/configuration.md#phase-requirements), is refused before anything connects, with every problem listed. Any phase name runs; [`phases:`](../../reference/configuration.md#phase-requirements) in `testerkit.yaml` changes its rules.

Two flags run a profile of another phase without its records counting:

- `--test-phase development` runs the profile's settings without the phase's rules, for scripts and debugging with mocks.
- `--rehearse` holds the run to the phase's rules, mocks refused and serial asked, and records it as `development`.

Mock instruments are decided by, in order: `--mock-instruments` /
`--no-mock-instruments`, `TESTERKIT_MOCK_INSTRUMENTS`, the profile's
`mock_instruments`, `testerkit.yaml`, then off. Auto-confirm is decided by
`--auto-confirm`, `TESTERKIT_AUTO_CONFIRM`, then the profile's `auto_confirm`.

A run an AI agent starts through the MCP `testerkit_run` tool (or an HTTP call declaring
`started_by: "agent"`) with real instruments is refused if auto-confirm is on from any source: `--auto-confirm` (the request's `auto_confirm`, or in pytest's `addopts` / `PYTEST_ADDOPTS`),
`TESTERKIT_AUTO_CONFIRM`, or the profile's `auto_confirm` (the profile named by the request, `addopts`, `TESTERKIT_TEST_PROFILE` or `default_profile`). Mock instruments lift the refusal.
Launches a person starts are unchanged. An agent that runs the command line from its own
shell is not covered; the AI host's permission rules govern that.

## Run a profile that is not saved

`POST /api/runs` and the MCP `testerkit_run` tool take an `inline_profile`: the body of a profile file, validated against the profile schema, used for that one run in place of a named profile. It cannot be combined with `test_profile` or `no_test_profile`, and it replaces the project's `default_profile`. Nothing is written to `profiles/`; the run records the body as an `inline` section of its config manifest and runs as `profile_id` `inline`. Its `auto_confirm` and `mock_instruments` are read exactly as a named profile's. Use it to run a profile an agent just wrote; save it with the `testerkit` tool (`action="save"`) to keep it. See [MCP integration](../overview/mcp-integration.md#testerkit_run). `marks:` on a profile step is refused with a 422: marks are not accepted in inline bodies for now, so use a profile file. A `callable:` limit may name a function (`my_limits.vout`); Python text in it is refused with a 422, because a launch can name code that is already on the machine but cannot contain code. A step's `mocks:` is allowed in `development`; in any other phase the run does not start.

## Inspect a profile

```bash
testerkit profile list                           # name, phase, sequence, step overrides
testerkit profile list --test-phase production   # only that phase
testerkit profile show production                # the profile as written
```

`profile show` prints the profile as written; `--json` gives the resolved view: each
step of its sequence with the layer every limit comes from (`profile`, `step`, `sequence default`, or `removed by profile` / `removed by step` for a `null` limit) and the marks the step carries, and what each `steps:` key
names. The resolved view is the same as `GET /api/profiles/{name}` and the MCP
`profile` kind. A profile with no sequence also lists its `steps:` keys with the
tests they name.

## Traceability

The profile's name is recorded on the run as `profile_id`. The run row also
carries `test_phase`, `git_commit`, `git_branch` and `git_remote`. To reproduce a
run, check out the recorded commit and repeat the same command line.

## See also

- [sequences.md](sequences.md) — the steps a profile overrides
- [Concepts → Sequences](../../concepts/execution/sequences.md) — the override order
- [Reference → Configuration](../../reference/configuration.md) — the `profiles/` schema
- [Example 07-profiles](../../../examples/07-profiles/README.md) — one sequence, three profiles
