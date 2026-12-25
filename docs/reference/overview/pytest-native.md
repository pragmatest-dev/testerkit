# pytest-native reference

TesterKit is a hardware test **platform**; pytest is its test runner. The bundled pytest plugin slots into a stock pytest install with zero configuration — every pytest concept (collection, fixtures, markers, plugins, `conftest.py`, command-line flags) works unchanged. This page is the map of what pytest gives you natively and what the plugin layers on top. For the plugin's own surface see [TesterKit fixtures](../pytest/fixtures.md) and [TesterKit markers](../pytest/markers.md). Recording results from other sources, such as LabVIEW or TestStand, is covered under [Integrations](../../integration/).

## Collection

The bundled pytest plugin uses pytest's default collection — no custom file collectors.

| Convention | Default |
|---|---|
| Test files | `tests/test_*.py` or `tests/*_test.py` |
| Test classes | classes named `Test*` (no `__init__`) |
| Test functions / methods | functions named `test_*` |
| Override | standard pytest `python_files` / `python_classes` / `python_functions` in `pyproject.toml` |

What TesterKit adds at collection time:

- With `--sequence <id>` (or `default_sequence` in `testerkit.yaml`), `sequences/<id>.yaml` is collected as one item per step, in file order. Each step's `limits`, `sweeps`, `mocks` and the other step keys become the item's TesterKit markers. `testerkit_sweeps` expands into one pytest case per row exactly as if you had written `@pytest.mark.parametrize` — pytest still owns the case multiplication. See [Sequence configuration](../configuration.md#sequence--sequencesidyaml) and [How-to → Sequences](../../how-to/execution/sequences.md).
- Profiles (`--test-profile=<name>`) can add marks, such as `skip`, to items through a `marks:` entry of its `steps:`.

With no sequence selected, pytest collects tests as usual and the inline `testerkit_*` markers drive limits and sweeps.

## Fixtures

pytest's fixture model is unchanged.

- **All four scopes work.** `function`, `class`, `module`, `session` — choose the one that matches your resource cost.
- **Resolution by name.** Take a fixture in the test signature; pytest resolves it from the nearest `conftest.py` upward, then from registered plugins (TesterKit included).
- **Yield fixtures, finalizers, request injection** all work as pytest documents them.
- **`autouse=True`** works. TesterKit uses an autouse-session fixture internally so every test records measurements without taking a recording fixture as an argument.

You can write your own fixtures in `conftest.py` alongside TesterKit's. A common pattern is a project-local `uut` factory wrapping the TesterKit `uut` session fixture, or a per-class hardware-setup fixture that takes `instruments` as a dependency.

The fixtures the TesterKit plugin contributes are documented in [TesterKit fixtures](../pytest/fixtures.md).

## Markers

pytest's marker mechanism is unchanged. All of these work on TesterKit tests as documented in the pytest manual:

| Marker | Use |
|---|---|
| `@pytest.mark.parametrize` | Generate one pytest case per row. Stack to cross-product. |
| `@pytest.mark.skip` / `@pytest.mark.skipif` | Skip the test (with optional condition). |
| `@pytest.mark.xfail` | Mark as expected-to-fail; surfaces as `XFAIL` / `XPASS`. |
| `@pytest.mark.usefixtures("a", "b")` | Require fixtures without taking them in the signature. |
| `@pytest.mark.filterwarnings` | Per-test warning filters. |
| Custom markers via `pytest.ini` / `pyproject.toml` | Register and filter with `-m`. |

The nine `@pytest.mark.testerkit_*` markers TesterKit adds are registered the same way as native markers and stack with them (with one constraint — see the [no-stacking rule](../pytest/markers.md#no-stacking-rule) for TesterKit markers). See [TesterKit markers](../pytest/markers.md) for full details.

`@pytest.mark.parametrize` and `@pytest.mark.testerkit_sweeps` interoperate: both feed the same `inputs` lane on the vector row (query with `FieldRef.input(name)`).

## conftest.py

Works as pytest documents it. Place a `conftest.py` in `tests/` (or a subdirectory) for fixtures and hooks that apply to that scope. Common uses with TesterKit:

- Project-local fixtures that wrap or extend TesterKit's (a typed `uut` accessor, a per-class measurement helper).
- `pytest_addoption` for project-specific CLI flags.
- `pytest_collection_modifyitems` for project-specific item filtering. (TesterKit's hook is in the plugin and runs alongside, not instead of, yours.)
- `pytest_runtest_setup` / `_teardown` for per-test setup beyond what fixtures express.

The TesterKit plugin loads via the standard pytest entry-point mechanism — no `conftest.py` manipulation needed.

## Command-line flags

All pytest flags work. The ones that matter most for hardware test work:

| Flag | Purpose |
|---|---|
| `-k "expr"` | Run tests whose nodeid matches the substring expression. |
| `-m "marker"` | Run tests whose markers match the boolean expression. |
| `-x` / `--maxfail=N` | Stop after the first failure / Nth failure. |
| `--lf` / `--ff` | Run last-failed / failed-first (uses pytest's cache). |
| `--collect-only -q` | Show what would run without running. |
| `-v` / `-q` | Verbose / quiet. |
| `--tb=short` / `--tb=line` / `--tb=no` | Traceback style. |
| `-p no:plugin` | Disable a specific plugin. |
| `--co` | Alias for `--collect-only`. |

TesterKit adds the flags below.

<!-- Generated from pytest_addoption; regenerate with
     `uv run python scripts/generate_reference_docs.py pytest-native` after editing the hook. -->

<!-- GENERATED:pytest-plugin-flags:start -->
| Flag | Type | Default | Description |
|---|---|---|---|
| `--uut-serial` | `text` |  | UUT serial number |
| `--uut-serials` | `text` |  | Per-site UUT serials: 0=SN1,1=SN2 (by index) or left=SN1,right=SN2 (by name) |
| `--site` | `text` |  | Physical fixture site for this single-process run (e.g. ``0``, ``1``, or a named site like ``left``). Use this when running a single UUT against a specific position in a multi-site fixture so the run records which site was exercised. Multi-site orchestration uses ``--uut-serials`` instead — supplying both is an error. |
| `--uut-part-number` | `text` |  | UUT part number |
| `--uut-revision` | `text` |  | UUT revision |
| `--uut-lot-number` | `text` |  | UUT lot/batch number (mirrors TESTERKIT_UUT_LOT_NUMBER env var) |
| `--station` | `text` |  | Station ID or YAML path. Bare id looks up ``stations/<id>.yaml``; a value with ``/`` or ``.yaml``/``.yml`` is used as an explicit path. When unset, the resolver tries hostname auto-match against station assets and stations/*.yaml ``hostname:`` fields, then falls back to ``ProjectConfig.default_station``. |
| `--station-serial` | `text` |  | Serial number of the station copy to run on. Names the copy's asset record and so the station definition it belongs to; with --station, it must be a copy of that station. A serial no asset has is an error. |
| `--sequence` | `text` |  | Sequence id: run the steps of ``sequences/<id>.yaml``. Test paths, step ids, ``-k`` and ``-m`` narrow the run to the steps they match. |
| `--no-sequence` | `flag` | `False` | Run without a sequence even when ``default_sequence`` is set in testerkit.yaml. |
| `--operator` | `text` |  | Operator id (badge or login). Default: an `operator_id` required input, else the OS login user. |
| `--data-dir` | `text` | *resolved at runtime* | Directory for Parquet results (default: platform data dir) |
| `--mock-instruments` | `flag` | `False` | Use mock instruments instead of real hardware. Resolution: this flag > TESTERKIT_MOCK_INSTRUMENTS env var > the profile's `mock_instruments:` > testerkit.yaml `mock_instruments:` > false. |
| `--auto-confirm` | `flag` | `False` | Do not ask the operator: press Continue on confirms and answer every other prompt with its stand-in (`auto_answer:` / `auto_answers:`). Same switch as the TESTERKIT_AUTO_CONFIRM env var; the flag wins. Only a run in development starts with it. |
| `--no-mock-instruments` | `flag` (inverse) | `True` | Use real hardware (overrides TESTERKIT_MOCK_INSTRUMENTS env and a profile's or testerkit.yaml's `mock_instruments: true`). |
| `--fixture` | `text` |  | Fixture ID or YAML path. Bare id looks up ``fixtures/<id>.yaml``; a value with ``/`` or ``.yaml``/``.yml`` is used as an explicit path. When unset, the resolver tries the active profile's ``fixture:`` field, then ``ProjectConfig.default_fixture``, then the single-file fallback in ``fixtures/``. |
| `--fixture-serial` | `text` |  | Serial number of the fixture copy on the bench (env TESTERKIT_FIXTURE_SERIAL). Must belong to an asset of the chosen fixture definition or one it builds on; a serial no asset has is recorded as given, for a copy with no record yet. |
| `--test-phase` | `text` |  | The phase the run is saved in and whose rules it must meet: development (default, no rules) or any other name, with the rules `phases:` in testerkit.yaml sets for it. Typed with a profile of another phase, only development is accepted: it runs the profile without the phase's rules. |
| `--rehearse` | `flag` | `False` | Run exactly as the phase asked for requires, but save the run as development, so it does not count. |
| `--test-profile` | `text` | *resolved at runtime* | Named profile from `profiles/` (its phase, fixture, sequence and step overrides for the session). |
| `--no-test-profile` | `flag` | `False` | Skip profile resolution. Use when profiles are declared but you want to run with bare project defaults (ad-hoc runs). |

Plus dynamic flags generated from `testerkit.yaml`: every `required_inputs:` key becomes `--<required-input-key>`. See [how-to/profiles.md](../../how-to/execution/profiles.md) for what a profile sets (`--test-profile` picks one by name).
<!-- GENERATED:pytest-plugin-flags:end -->

## Plugins that interact with TesterKit

| Plugin | Notes |
|---|---|
| **pytest-rerunfailures** | Powers `@pytest.mark.testerkit_retry`. It ships as a TesterKit dependency; the translation happens in the plugin. |
| **pytest-xdist** | Parallel execution. Generally **not** appropriate for hardware tests on a single bench (instruments aren't reentrant). Fine for mock-only suites and CI lint passes. |
| **pytest-cov** | Code coverage. Works unchanged on test files; collects coverage on the test code, not on instrument drivers behind hardware. |
| **pytest-html** / **pytest-json-report** | Independent of TesterKit's own event log + parquet output. Run them alongside if you want pytest-flavored reports too. |

## Discovery vs activation

Two things to keep separate:

- **Discovery** is pytest's: what `tests/test_*.py` files match, what items they expose. TesterKit has no opinion here.
- **Activation** is TesterKit's: which station, part, fixture, profile is loaded for the session. Driven by the CLI flags above (or by `default_station:` / `default_profile:` in `testerkit.yaml`).

A test that runs on a bringup tier with no station YAML and a test that runs on a factory tier with full traceability are **collected identically**. The activation context decides what fixtures resolve to and what limits `verify` finds.

## See also

- [TesterKit fixtures](../pytest/fixtures.md) — all the fixtures the plugin contributes
- [TesterKit markers](../pytest/markers.md) — the nine `testerkit_*` markers and their sequence-step equivalents
- [Sequence configuration](../configuration.md#sequence--sequencesidyaml) — sequence file keys and how a step's fields combine
- [CLI reference](../cli.md) — full flag list, including the non-pytest commands (`testerkit serve`, `testerkit runs`, etc.)
- [pytest documentation](https://docs.pytest.org/en/stable/) — canonical reference for everything in the "pytest-native" half of this page


**Related quadrants:**

- [Concepts → Overview](../../concepts/overview/index.md) — concepts entry point for this category
- [How-to → Overview](../../how-to/overview/index.md) — how-to entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
