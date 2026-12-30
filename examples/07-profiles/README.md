# Stage 7 — Profiles

Separate the *scenario* (development vs. production vs. characterization) from
the *bench fact* (which characteristic a test references). The steps live in one
sequence; each scenario is a profile file that picks the sequence and overrides
a few of its steps.

## Diff from stage 6

- Added `sequences/rail.yaml` — the four rail checks as steps, with the sweep over
  `vin` and one default limit for each measurement: `rail_3v3` (±2 %) and
  `idle_current` (±20 %), named after the part's characteristics.
- Added `profiles/development.yaml` — runs `rail`, loose (±5 %) limits on the two
  rail steps.
- Added `profiles/production.yaml` — runs `rail`, tight (±1 %) limits and the
  `buck_3v3_bench` fixture.
- Added `profiles/characterization.yaml` — runs `rail` with a wider `vin` sweep
  and the `rail_3v3` limit removed.
- `testerkit.yaml` sets `default_sequence: rail` and `default_profile: development`.

## Run it

Bare `pytest` runs the `rail` sequence under the `development` profile. Pick
another profile by name:

```bash
cd examples/07-profiles

# Development: ±5 % limits, 3-row sweep
uv run pytest -v

# Production's limits, on mocks: ±1 %
uv run pytest --test-profile production --test-phase development -v

# Characterization's sweep, on mocks: 8 rows, no rail limit
uv run pytest --test-profile characterization --test-phase development -v
```

This chapter runs on mock instruments, and a phase other than `development` does not start
with mocks. `--test-phase development` runs a profile's limits, sweeps and steps with
`development`'s policies, and saves the run there. On a bench with real instruments and
committed test files, drop the flag: `uv run pytest --test-profile production -v`.
`--rehearse` runs it with every policy of its phase and saves the run under that phase, marked
as a rehearsal, so yield and the other metrics leave it out.

## Why profiles

Scenarios diverge — development is loose, production is strict,
characterization records without judging — but the **test code** and the
**sequence** are the same everywhere. A profile holds only what changes: its
phase, fixture, stations, and the step settings it overrides. One profile file
shows what "production" means differently from "development".

A profile's `steps:` are keyed by step name. An entry changes only the fields it
writes; a limit entry replaces that limit whole, and `rail_3v3: null` removes it.
A key that names no step of the sequence is an error at start-up.

A profile does not extend another one. A setting shared by every scenario goes
in the sequence.

## Picking a profile

- `--test-profile <name>` picks one for a run.
- Bare `pytest` uses `TESTERKIT_TEST_PROFILE` if set, otherwise `default_profile` in `testerkit.yaml`.
- `--no-test-profile` skips both defaults. For example, `TESTERKIT_TEST_PROFILE=production uv run pytest --no-test-profile --test-phase development` runs without a profile.
- The profile's `sequence:` selects the sequence; `--sequence` naming a different
  one is an error.

## The road ahead

With all seven stages in place you've seen the full arc:

```
vanilla pytest
  → verify + Parquet
    → testerkit_limits marker
      → sequence file
        → station + catalog
          → part + fixture connections
            → profiles
```

Every layer you add is optional. A real project can sit at stage 4 forever if
the UUT never grows; stage 7 unlocks scenario variation when the part actually
needs it.
