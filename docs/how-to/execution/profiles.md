# Profiles — Named Config Sets

A **profile** is a named set of overrides that applies across a
session. You select one per run: validation on Monday, production on
Tuesday, a quick debug profile for bench work. Profiles live as one file
per scenario under `profiles/*.yaml` (or inline under `testerkit.yaml`) and
are selected by matching selection tags — `--test-phase=production --variant=tps54302`
picks exactly one profile whose declared `facets:` tags match.

Profiles use the **same marker fields as a [sequence](sequences.md) step**:
TesterKit marker fields (`limits`, `sweeps`, …) at the profile root and a recursive
`tests:` tree mirroring pytest's node-id structure (classes are
branches with their own marker fields plus nested `tests:`; functions
are leaves). If you already know how to write a sequence step, you already
know the fields of a profile — session scope. A profile applies to bare
`pytest` runs; it does not apply to the steps of a sequence yet.

## Create and run a profile

1. Add `profiles/validation.yaml` with a `facets:` line and your
   overrides:

   ```yaml
   facets: {test_phase: validation}
   limits:
     output_voltage: {characteristic: output_voltage, tolerance_pct: 1}
   ```

   This narrows the `output_voltage` limit of the `testerkit init --tier bench` scaffold from the part spec's ±2% to ±1% around 3.3 V. Keep `characteristic:` in the override: without it the test has no characteristic in scope, `context.connections` is `None` and the scaffold's per-pin loop fails. A `low:` / `high:` next to `characteristic:` is judged as written and the part spec's band is not read (`low` / `high` and `tolerance_pct:` / `tolerance_abs:` are not combined in one entry). A profile `sweeps:` entry for `vin` would not work on that scaffold: its test already sweeps `vin` in a marker, and the run stops at collection with `duplicate parametrization of 'vin'`.

2. Run `pytest --test-phase=validation -x -vv`.

The file's stem (`validation`) is the profile name. The `facets:` block
declares the selection tags that `--test-phase=validation` must match.
Bare `pytest` with no flags runs on `default_profile` from `testerkit.yaml`.
When profiles exist and `default_profile` is not set, bare `pytest` runs with
no profile and the report header prints a tip:

```cli
testerkit: no profile (available: production, validation — use --test-profile <name>)
```

A project with no profile files prints no tip. `--no-test-profile` also
suppresses it.

Profiles do not carry pytest options (`-x`, `-vv`, `-n`, `--junitxml`). Pass
those on the command line, or set project-wide ones in `pytest.ini` or
`pyproject.toml` (see [Pytest options](#pytest-options)).

## Why profiles?

Hardware test suites run the same tree under many conditions:

- Validation: one voltage, one temperature, skip slow tests.
- Production: full vectors, corner temperatures, retries on flaky cases.
- Debug: single test (verbosity and fail-fast are command-line flags).

Neither CLI flags nor inline markers fit this:

- CLI flags are ephemeral and can't declare per-test overrides.
- Inline markers are code-adjacent: one set per test, versioned with
  the test.

Profiles sit between those two — versioned YAML, session-wide,
overlaid on top of inline markers.

## Selecting a profile

Profiles declare selection tags under `facets:`; CLI flags query those tags.

```bash
pytest --test-phase=validation                   # one tag
pytest --test-phase=production --variant=tps54302   # two tags
pytest --test-phase=production --mock-instruments   # tag + other flags
pytest                                           # no tags → default_profile, or no profile
pytest --test-profile=validation               # select by name directly (bypassing facet matching)
```

TesterKit auto-synthesizes a `--<key>=<value>` CLI flag for every `facets:`
key declared under any profile, except `test_phase` (the built-in
`--test-phase` flag). The query must match exactly one profile:

- Zero matches → the run errors and lists the declared facet combinations.
- Multiple matches → the run errors and lists the matching profile names;
  add a facet flag or pass `--test-profile=<name>`.

A profile that does not declare a queried facet key does not match.

A facet key must not collide with a pytest option that already exists.
`part`, `station`, `fixture` and `operator` are TesterKit options, so a
profile with `facets: {part: tps54302}` makes pytest fail at startup with a
duplicate-option error. (`--part` itself is a hidden stub: passing it stops
the run with a message pointing at `--uut-part-number`; select the part with
that flag, not a facet.) The same holds for any key that matches an option
from another plugin. Pick a key such as `variant`.

`--test-profile=<name>` selects by profile name directly, bypassing facet
matching; a profile with no `facets:` can be selected this way, or through
`default_profile`. Facet flags passed alongside cross-check against the
named profile's declared facets and error on mismatch.

## Profile shape

A profile uses the same marker fields as a sequence step
plus these profile-only fields:

| Field                | Type                                 | Purpose                                     |
|----------------------|--------------------------------------|---------------------------------------------|
| `facets`             | `dict[str, str]`                     | Exact-match selection tags for CLI          |
| `extends`            | `str \| None`                        | Parent profile name (single parent)         |
| `description`        | `str \| None`                        | Documentation in the YAML; not displayed by `testerkit show` |
| `stations`           | `list[str] \| None`                  | Station definitions this profile accepts; a station outside the list stops the run at session start (a variant passes when its base is listed). Omitted = any station |
| `fixture`            | `str \| None`                        | Declare the fixture this profile targets    |
| `verify_requires_limit` | `bool \| None`                    | When `false`, `verify()` records without judging when no limit resolves |
| `runner`             | `dict[str, Any]`                     | Runner-specific options: `markexpr`, `keyword`, `markers` (ecosystem markers). `plugins`, `parallelism` and `timeout` are accepted but TesterKit does not apply them. `addopts` is a load error |
| `limits` / `sweeps` / `mocks` / `characteristics` / `connections` / `retry` / `prompts` | (TesterKit marker fields) | Applied to **every** test in the session |
| `tests`              | `dict[str, TestEntry]`               | Per-class / per-test overrides (recursive)  |

A profile `limits:` entry replaces the inline marker entry of the same
name whole, so it restates everything the limit needs: a `tolerance_pct`
entry names its own `characteristic:` (or `nominal`), as in the example below, and the test
iterates `context.connections` when the fixture maps that characteristic's pin.

TesterKit marker fields live directly on the profile. Ecosystem markers
(`flaky`, `skipif`, `parametrize`, …) live under `runner.markers:`;
the active runner plugin applies them.

```yaml
limits:                                    # applies to every test
  v_rail: {characteristic: output_voltage, tolerance_pct: 5.0}
sweeps:                                    # nested loops
  - {vin: [4.5, 5.0, 5.5]}
runner:
  markers:
    - flaky: {reruns: 2, reruns_delay: 1}
    - skipif: "not os.getenv('HAS_BENCH')"
```

Root-level fields apply to every test. A root-level `sweeps` entry
parametrizes every test in the session, so a test without a `vin`
argument fails at collection. Put per-test sweeps under `tests:`.

A config mark beats an inline decorator of the same name for single-valued
marks: a test decorated `@pytest.mark.timeout(5)` under a profile with
`runner.markers: [{timeout: 60}]` sees `timeout(60)` as its closest `timeout` mark. The same
holds for `retry`, `connections` and `characteristics` set in a profile:
they beat the test's `@pytest.mark.testerkit_retry`,
`testerkit_connections` and `testerkit_characteristics` decorators. See
[`runner.markers` vs decorators](../../reference/pytest/markers.md#runnermarkers-vs-inline-decorators).

## Pytest options

A profile that contains `addopts` under `runner:` fails the project load:

```cli
$ pytest --test-phase=validation
ERROR: <project>/profiles/validation.yaml: runner.addopts: a profile cannot carry pytest options
  Fix: project-wide options go in pytest.ini or pyproject.toml [tool.pytest.ini_options] addopts; per-run options (-m, -k, -n, -x, --junitxml) go on the command line
```

Every profile is checked, selected or not, so the error appears even when
the offending file is not the profile you picked. The same check runs under
`testerkit validate testerkit.yaml`. At pytest startup the error prints as a
usage error (exit code 4). Put project-wide options in `pytest.ini`:

```ini
[pytest]
addopts = --strict-markers
```

Per-run options go on the command line next to the profile selection:
`pytest --test-phase=production -n 4 --junitxml=out.xml`. A profile can
still set `runner.markexpr` and `runner.keyword` (the `-m` and `-k`
selections) and `runner.markers`.

Per-test keys disambiguate by class when a file has two classes with
the same method name:

```yaml
tests:
  TestRails.test_rail:     # qualified — matches TestRails.test_rail
    limits:
      v_rail: {characteristic: output_voltage, tolerance_pct: 1.0}
  test_standalone:         # bare — matches any test named test_standalone
    runner:
      markers:
        - skip: "bench required"
```

The qualified form wins over the bare shorthand when both are present. A
bare key also matches a method of that name inside a class, unless the class
has a nested or dotted (`Class.method`) entry for it.

## Scenario file per combination

One file per facet combination lives under `profiles/`. Each file's
**stem** becomes the profile name:

```
project/
├── testerkit.yaml
├── profiles/
│   ├── power_family.yaml              # family base (no facets → not selectable by facets)
│   ├── production-tps54302.yaml       # extends: power_family
│   ├── production-tps54303.yaml       # extends: power_family
│   └── characterization.yaml          # standalone
├── parts/
├── stations/
└── tests/
```

The loader reads **both** `testerkit.yaml`'s inline `profiles:` block and
every `profiles/*.yaml` file. A name conflict across the two sources
raises a configuration error at project load that names the file and the
field.

Families are just parent profiles with no `facets:` block. Facet flags
never match them, so they serve as `extends:` targets; they can still be
selected with `--test-profile=<name>` or `default_profile`.

## `extends:` chain

A child profile inherits from a single parent via `extends:`. Child
values override the parent on the same key; everything else is inherited.
For how inline markers and sequences layer, see
[Concepts → Sequences](../../concepts/execution/sequences.md).

```yaml
# profiles/power_family.yaml — shared base, no facets
description: "Shared base for all tps5430x power converters"
runner:
  markexpr: "not slow"
tests:
  TestRails.test_rail:
    limits: {v_rail: {low: 3.2, high: 3.4}}
  TestRails.test_output:
    sweeps:
      - {load: [0.1, 0.5, 0.9]}
```

```yaml
# profiles/production-tps54302.yaml
facets: {test_phase: production, variant: tps54302}
extends: power_family
tests:
  TestRails.test_rail:
    limits: {v_rail: {low: 3.25, high: 3.35}}     # tightens family
```

```yaml
# profiles/production-tps54303.yaml
facets: {test_phase: production, variant: tps54303}
extends: power_family
# inherits family limits; no per-variant trim
```

```yaml
# profiles/characterization.yaml — wide sweep, record-only
facets: {test_phase: characterization}
verify_requires_limit: false   # verify() records without judging when no limit resolves
tests:
  TestRails.test_rail:
    sweeps:
      - {vin: [3.0, 3.3, 3.6, 4.0, 4.5, 5.0, 5.5, 6.0]}
```

`verify_requires_limit: false` flips `verify()` to record-only when no limit resolves from any source — the same test bodies that judge in `production` record values in `characterization` without failing. Default is to require a limit.

`pytest --test-phase=production --variant=tps54302` resolves:

- Single match: `production-tps54302`.
- Chain walked parent-first: `power_family` → `production-tps54302`.
- `test_rail` limits: child's `{low: 3.25, high: 3.35}` wins over
  parent's `{low: 3.2, high: 3.4}`.
- `runner.markexpr: "not slow"` inherited from family.

Merge rules across the chain (and from inline marker to profile):

- `limits` and `prompts` merge per key; the child's entry replaces the parent's.
- `sweeps`, `mocks` and `runner.markers` concatenate, parent first. Two
  sweeps (or `parametrize` entries) on the same argument name make pytest
  fail at collection.
- `characteristics`, `connections` and `retry` are replaced by the child's value.
- `runner.markexpr` and `runner.keyword`, `description`, `stations`,
  `fixture` and `verify_requires_limit` take the child's value.

Cycles, unknown parents and `addopts` are checked for every profile at
project load (and by `testerkit validate testerkit.yaml`). Each raises a
configuration error naming the file, the field (`extends` or `runner.addopts`) and the fix.

## Test phase and mocks

`test_phase` is the conventional `facets:` key for deployment stage
(`validation` / `production` / `characterization`). Pass
`--test-phase=production` to select a profile whose
`facets: {test_phase: production}` matches.

**Run record stamp.** A dirty git tree, no git repository, or a
session-wide mock setting (`--mock-instruments`) demotes the recorded `test_phase` stamp to
`development` — the profile still applies (limits, markers, fixtures all
fire as production), but the run record is stamped `development` so
production dashboards never treat it as a real production run. A run
without `--test-phase` is also stamped `development`.

## Worked example

```yaml
# testerkit.yaml — project config; the profiles below live in profiles/*.yaml
name: power_board_project
default_station: bench_1
```

```yaml
# profiles/validation.yaml — quick pre-merge sweep
description: "Quick sweep for pre-merge validation"
facets: {test_phase: validation}
runner:
  markexpr: "not slow and not hardware"
tests:
  TestRails:
    tests:
      test_rails:
        sweeps:
          - {vin: [5.0]}
          - {temperature: [25]}
  TestSlow:
    tests:
      test_long_soak:
        runner:
          markers:
            - skip: "not run in validation"
```

```yaml
# profiles/production.yaml — full sweep, retries
description: "Full sweep, production-grade retries"
facets: {test_phase: production}
tests:
  TestRails:                              # class branch
    runner:
      markers:
        - flaky: {reruns: 2, reruns_delay: 2}   # class-wide retries
    tests:
      test_rails:                         # nested method
        sweeps:
          - {vin: [4.5, 5.0, 5.5]}
          - {temperature: [25, 85]}
          - {load: [0.1, 0.4, 0.8]}
```

```yaml
# profiles/debug.yaml — one test; run with: pytest --test-phase=debug -x -vv -s
description: "Single test"
facets: {test_phase: debug}
runner:
  keyword: "test_output_voltage"
```

## Provenance

The report header prints the profile in effect:
`testerkit: profile=<name>`. The profile name is recorded on the run as `profile_id`
(`validation` in the example above). The facet values are not written separately; the run row
carries `test_phase`, `git_commit`, `git_branch` and `git_remote`. To reproduce a
run, check out the recorded commit and repeat the same command line.

## Limits of profile selection

- Wildcards / globs on facet values. Exact-match only. Family sharing
  goes through `extends:`, not `part: "tps5430*"`.
- Multi-parent `extends:`. Single parent per profile; chains are linear.
- Multi-match facet composition. Exactly one profile must match the
  query. Ambiguous queries error and list the matching profile names.
- Per-directory profile stacking. `profiles/*.yaml` is flat.
- Runtime profile switching mid-session. Session-scoped.
- Marker *removal* in child profiles. Child overrides by replacement;
  no negative markers.

## See also

- `docs/reference/configuration.md` — full `profiles:` schema
- [writing-tests.md](writing-tests.md) — marker mechanics and sequence YAML
- [sequences.md](sequences.md) — the list of tests a run executes, with per-step config
- Pytest plugins commonly combined with profiles:
  - [pytest-rerunfailures](https://github.com/pytest-dev/pytest-rerunfailures)
  - [pytest-xdist](https://github.com/pytest-dev/pytest-xdist)
  - [pytest-timeout](https://github.com/pytest-dev/pytest-timeout)
