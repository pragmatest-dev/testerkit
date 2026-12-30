---
name: testerkit-profiles
description: Use when a user wants different limits, sweeps, mocks, or fixture/station wiring depending on the run scenario — e.g. looser limits in development vs tight in production, or a characterization run — chosen by profile name at run time.
---

# Scenario-varying runs with profiles

A **profile** (guide: `testerkit docs show profiles/write-a-profile`) is one file, `profiles/<name>.yaml`, that says how a run of a
sequence differs for one scenario. You pick it by name with `--test-profile`.
Reach for one only when the request is a **recurring scenario**
("production", "characterization") — not a one-off knob (use a CLI flag) and
not a permanent change (edit the sequence file or the test's inline markers;
see `testerkit-tests`).

## 1. Write the profile

```yaml
# profiles/production.yaml
description: "Production line, tighter than development"
test_phase: production            # the run's phase
sequence: buck                    # the sequence this profile runs
stations: [production_bench]      # the chosen station (or one it builds on with base:) must be listed
fixture: buck_3v3_production      # CLI --fixture-definition wins
steps:                            # overrides keyed by step path
  rail:
    limits:
      v_rail: {low: 3.25, high: 3.35, unit: V}
  lid_check: {skip: true}
```

Other keys: `params` and `roles` (the sequence's interface; need `sequence`),
`mock_instruments`, `use_auto_answers`, `on_fail` and `on_error` (the run's default for a step
with none of its own; a step's own value wins), and `timeout_seconds` (the time for the whole
sequence, in place of the value at its top; no step takes it over). A key that has moved is an error naming its new home; any other unknown key is an error too. A
profile does not extend another one, select tests (`-k`, `-m` go on the command
line) or set pytest options (they go in `pytest.ini`): a setting every scenario
shares goes in the sequence.

## 2. Step overrides

`steps:` is keyed by the step's `name`, or `call/child` inside a call step. An
entry changes only the fields it writes: `limits`, `params`, `prompts` and
`auto_answers` merge by name (`v_rail: null` removes a limit); every other
field replaces whole; `skip: true` (or a reason) skips the step and `skip: false` runs one the sequence skips. A key naming no step of the
sequence is an error listing the steps; a real step narrowed away by `-k`,
`-m` or a test path is silent.

Without `sequence:`, a key names a discovered test: `test_name`,
`Class/method` or a node id, and takes the marker fields and `skip`. A key that
names no test anywhere in the project is an error.

## 3. Select it

```bash
pytest --test-profile=production       # by name
pytest                                 # default_profile in testerkit.yaml, else no profile
pytest --no-test-profile               # none
```

With profile files but no selection, the header prints a tip listing the names.
`--sequence` naming a different sequence than the profile's is an error, and so
is `--test-phase` naming a different phase than the profile's `test_phase`
(`--test-phase development` is allowed).

## Where a profile sits

```
test's own code → sequence → step → profile → CLI flags
```

The profile is the last file layer. Outside `development` a run with mocks or
auto answers on, or uncommitted test files, does not start by default
(`require_real_hardware`, `require_operator_answers`, `require_committed_files`).

## What a phase requires is not in the profile

A profile picks the phase (`test_phase:`); what a run of that phase must satisfy
is repo-wide policy under `phases:` in `testerkit.yaml`, and a profile cannot
loosen it. Any phase name runs with the default policies; listing it there changes
them, and each policy
is a yes/no setting (`phases.production.require_calibration: true`); one
left out keeps its default. A run is saved in the phase it asked for, or it does
not start. `--test-phase development` runs a profile's settings without the policies;
`--rehearse` runs with the policies and saves the run in its phase with `run_rehearsal: true`,
which does not count; a reader outside TesterKit must check `run_rehearsal`. See
`testerkit docs show profiles/policies`.

## Inspect and validate

```bash
testerkit profile list [--test-phase production] [--sequence buck]
testerkit profile show production   # the profile as written (--json: steps resolved, with the layer of each limit)
testerkit validate                  # profiles/*.yaml against ProfileConfig
```

## Best-practice defaults
- Create a profile for a **recurring scenario**, never for a knob a user sets
  once — that's a CLI flag.
- Put what every scenario shares in the sequence; a profile holds only deltas.
- List `stations:` and `fixture` when a scenario always runs on one bench
  design — don't make the operator remember a matching `--fixture-definition`.

## Deeper
```bash
testerkit docs show profiles/write-a-profile
```
Sibling skills: `testerkit-tests` (inline limits, sequences, verb choice), `testerkit-mocks`
(per-test mock cascade), `testerkit-stations` (station definitions), `testerkit-sites`
(multi-site execution).
