---
name: testerkit-profiles
description: Use when a user wants different limits, sweeps, mocks, or fixture/station wiring depending on the run scenario — e.g. looser limits in development vs tight in production, or a characterization run — chosen by profile name at run time.
---

# Scenario-varying runs with profiles

A **profile** (guide: `testerkit docs show how-to/execution/profiles`) is one file, `profiles/<name>.yaml`, that says how a run of a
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
fixture: buck_3v3_production      # CLI --fixture wins
steps:                            # overrides keyed by step path
  rail:
    limits:
      v_rail: {low: 3.25, high: 3.35, unit: V}
  lid_check: {skip: true}
```

Other keys: `params` and `roles` (the sequence's interface; need `sequence`),
`mock_instruments`, `auto_confirm`, `on_fail`, `on_error` and `timeout_seconds`
(the run's default for a step with none of its own; a step's own value wins). A key that has moved is an error naming its new home; any other unknown key is an error too. A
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
is `--test-phase` naming a different phase than the profile's `test_phase`.

## Where a profile sits

```
test's own code → sequence → step → profile → CLI flags
```

The profile is the last file layer. A mock-instruments run, an auto-confirm run
or an uncommitted tree is recorded as `development` whatever the profile's phase,
and the run prints one line saying why.

## What a phase requires is not in the profile

A profile picks the phase (`test_phase:`); what a run of that phase must satisfy
is repo-wide policy under `phases:` in `testerkit.yaml`, and a profile cannot
loosen it (there is no command-line switch either). `phases.<phase>.require`
lists any of `unit_serial_recorded`, `fixture_serial_recorded`,
`instruments_in_calibration`, `measurements_linked_to_spec`,
`verify_limit_configured`, `required_inputs_recorded` and `bands_covered`; a written list replaces the phase's built-in one.
Requirements follow the recorded phase, so a mock run is held to `development`'s
list. The start banner lists what is in force. See
`testerkit docs show reference/configuration` (Phase requirements).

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
  design — don't make the operator remember a matching `--fixture`.

## Deeper
```bash
testerkit docs show how-to/execution/profiles
```
Sibling skills: `testerkit-tests` (inline limits, sequences, verb choice), `testerkit-mocks`
(per-test mock cascade), `testerkit-stations` (station definitions), `testerkit-sites`
(multi-site execution).
