# pytest options

Every option TesterKit adds to `pytest`, and the lines it adds to the session header.

<!-- GENERATED:pytest-options:start -->
## Unit

See [Unit identity](../runs/unit-identity.md).

| Option | Type | Default | Environment variable | Meaning |
|---|---|---|---|---|
| <a id="--site"></a>`--site` | text |  |  | Physical fixture site for this single-process run (e.g. `0`, `1`, or a named site like `left`). |
| <a id="--uut-lot-number"></a>`--uut-lot-number` | text |  | `TESTERKIT_UUT_LOT_NUMBER` | UUT lot/batch number (mirrors TESTERKIT_UUT_LOT_NUMBER env var) |
| <a id="--uut-part-number"></a>`--uut-part-number` | text |  | `TESTERKIT_UUT_PART_NUMBER` | UUT part number |
| <a id="--uut-revision"></a>`--uut-revision` | text |  | `TESTERKIT_UUT_REVISION` | UUT revision |
| <a id="--uut-serial-number"></a>`--uut-serial-number` | text |  | `TESTERKIT_UUT_SERIAL_NUMBER` | UUT serial number |
| <a id="--uut-serial-numbers"></a>`--uut-serial-numbers` | text |  |  | Per-site UUT serials: 0=SN1,1=SN2 (by index) or left=SN1,right=SN2 (by name) |

## Station and fixture

See [Run selection](../runs/run-selection.md).

| Option | Type | Default | Environment variable | Meaning |
|---|---|---|---|---|
| <a id="--fixture-definition"></a>`--fixture-definition` | text |  |  | Fixture ID or YAML path. |
| <a id="--fixture-serial-number"></a>`--fixture-serial-number` | text |  | `TESTERKIT_FIXTURE_SERIAL_NUMBER` | Serial number of the fixture copy on the bench (env TESTERKIT_FIXTURE_SERIAL_NUMBER). |
| <a id="--station-definition"></a>`--station-definition` | text |  |  | Station ID or YAML path. |
| <a id="--station-serial-number"></a>`--station-serial-number` | text |  |  | Serial number of the station copy to run on. |

## Sequence and profile

See [Run selection](../runs/run-selection.md).

| Option | Type | Default | Environment variable | Meaning |
|---|---|---|---|---|
| <a id="--no-sequence"></a>`--no-sequence` | switch |  |  | Run without a sequence even when `default_sequence` is set in testerkit.yaml. |
| <a id="--no-test-profile"></a>`--no-test-profile` | switch |  |  | Ignore the environment and project profile defaults for this run. |
| <a id="--sequence"></a>`--sequence` | text |  |  | Sequence id: run the steps of `sequences/<id>.yaml`. |
| <a id="--test-profile"></a>`--test-profile` | text |  | `TESTERKIT_TEST_PROFILE` | Named profile from `profiles/` (its phase, fixture, sequence and step overrides for the session). |

## Phase

See [Phases](../profiles/phases.md).

| Option | Type | Default | Environment variable | Meaning |
|---|---|---|---|---|
| <a id="--rehearse"></a>`--rehearse` | switch |  |  | Run exactly as the phase asked for requires, and save the run in that phase as a rehearsal, so it does not count. |
| <a id="--test-phase"></a>`--test-phase` | text |  | `TESTERKIT_TEST_PHASE` | The phase the run is saved in and whose policies it must meet: development (default, no policies) or any other name, with the policies `phases:` in testerkit.yaml sets for it. |

## Mocks and prompts

See [Mocks](../stations/mocks.md).

| Option | Type | Default | Environment variable | Meaning |
|---|---|---|---|---|
| <a id="--mock-instruments"></a>`--mock-instruments` | switch |  | `TESTERKIT_MOCK_INSTRUMENTS` | Use mock instruments instead of real hardware. |
| <a id="--no-mock-instruments"></a>`--no-mock-instruments` | switch |  | `TESTERKIT_MOCK_INSTRUMENTS` | Use real hardware (overrides TESTERKIT_MOCK_INSTRUMENTS env and a profile's or testerkit.yaml's `mock_instruments: true`). |
| <a id="--use-auto-answers"></a>`--use-auto-answers` | switch |  | `TESTERKIT_USE_AUTO_ANSWERS` | Do not ask the operator: press Continue on confirms and answer every other prompt with its auto answer (`auto_answer:` / `auto_answers:`). |

## Data

See [Data directory](../data/data-directory.md).

| Option | Type | Default | Environment variable | Meaning |
|---|---|---|---|---|
| <a id="--data-dir"></a>`--data-dir` | text | `data_dir` of testerkit.yaml |  | Directory for Parquet results (default: the project's data_dir, else the platform data dir) |
| <a id="--operator"></a>`--operator` | text |  |  | Operator id (badge or login). |

Each key under `required_inputs:` in testerkit.yaml adds an option of its name, with dashes: `--<key>`.

## Session header

See [Run a test](../runs/run-a-test.md).

| Line | Printed when |
|---|---|
| `testerkit: results → <folder>` | every run |
| `testerkit: no profile (available: <names> — use --test-profile <name>)` | the project has profiles and none is picked |
| `testerkit: closing this terminal stops the run; its cleanup still runs` | the output is a terminal |
| `station:  <name>   (<why>)` | TesterKit picked the station |
| `part:  <name>   (<why>)` | TesterKit picked the part |
| `sequence:  <name>   (<why>)` | TesterKit picked the sequence |
| `profile:  <name>   (<why>)` | TesterKit picked the profile |
| `testerkit: WARNING: on this Python an interruption (Ctrl-C, a step timeout) can skip a `finally` / `with` …` | Python 3.13 |
| `testerkit: phase '<phase>'` | every run that is not a rehearsal |
| `testerkit: Rehearsal of <phase>` | `--rehearse` |
| `testerkit: phase '<phase>' is not in testerkit.yaml: default policies apply …` | `testerkit.yaml` doesn't list the phase; with `-q` it comes at the end |
| `testerkit: requires <policy> (<source>)` | once for each policy in force |
| `testerkit: <policy> is off for '<phase>' (phases.<phase>.<policy>) …` | once for each default the project turns off |
| `Running without a sequence. Available: <ids> — use pytest --sequence <name>` | the run has no sequence |
<!-- GENERATED:pytest-options:end -->
