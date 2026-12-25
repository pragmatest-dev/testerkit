# Phases: the design

**Adopted by the owner 2026-12-22 (Y223). Not built.**

A phase is a stage in a product's testing, plus the rules a run must meet to count as that stage (owner, 2026-12-22: not adhering to the policy invalidates the phase). A run is saved in the phase it asked for, or it does not start.

## Words

- **Phase:** a stage and its rules. It is also which set of results a run is saved in; totals never mix phases.
- **Profile:** the limits, steps and settings a run uses, and the phase they are meant for.
- **Requirement:** a condition a phase insists on, such as calibration.
- **`development`:** the default phase, where anything goes, so nothing in it counts. This is the one reason it is special (owner, 2026-12-22: "it's literally the chaotic anything stage"). Every other phase has rules, so its numbers mean something.

## Rules

1. A run is never relabelled. When no phase is asked for, by flag, launch request, environment or profile, it is `development`. That includes a results client that sends none.
2. Outside `development`, a run with a mock of any kind (whole run, one role, a test's, sequence's or profile's `mocks:`) or with auto-confirm on does not start. This is fixed, not a setting.
3. Outside `development`, the test files must be committed. `files_committed: false` under a phase turns this off; its totals then say how many runs had uncommitted files.
4. Committed means: no file git tracks in the repository differs in content, every repository file the run loaded is tracked, and the run uses no inline sequence or profile. Notes, exports, caches and virtual environments do not matter. No git means not committed. The `-dirty` mark on `git_commit` uses the same test.
5. Requirements are yes/no settings under a phase. A line left out keeps its default; a phase with nothing under it (`golden:`) is valid. `development` requires nothing: every setting starts off there (owner, 2026-12-22: "Development should be the most permissive phase"). That changes `verify_limit_configured`, which is on in `development` today; the other existing defaults stay as they are. A requirement added in a later version starts switched off.
   | Setting | `development` | others |
   |---|---|---|
   | `verify_limit_configured` | off | on |
   | `unit_serial_recorded` | off | on |
   | `required_inputs_recorded` | off | on |
   | `files_committed` (new) | off | on |
   | `all_steps_selected` (new) | off | on |
   | `fixture_serial_recorded` | off | off |
   | `instruments_in_calibration` | off | off |
   | `measurements_linked_to_spec` | off | off |
   | `bands_covered` | off | off |

   `all_steps_selected` (owner adopted 2026-12-22, issue 75): a run whose sequence had steps left out for that launch, by `-k`, `-m` or a test path, does not start, and the steps are named. A `skip:` written in the sequence or profile is allowed. `--no-sequence` counts as leaving every step out when a sequence would otherwise have run, so it does not start either (owner, 2026-12-22); a phase with `all_steps_selected: false` allows it. In a project where no sequence would have run, the check does not apply.
   A rule nobody could check has not been met: with `measurements_linked_to_spec` or `bands_covered` on and no part selected, the run does not start (owner, 2026-12-22). The message says to select a part or turn the setting off for that phase. Today the check is skipped and the run can pass.
6. Replaced by Y245 (2026-12-24): any phase name runs, with the default rules; `phases:` changes them. A run of an unlisted name says so in one line, with the nearest listed one. So does the results client.
7. `--test-phase development` is a plain override: it runs any profile's settings with `development`'s rules, and saves the run there. It is the only phase a profile can be switched to, and only for one launch: a typed flag or a launch request, never a file or an environment variable.
8. `--rehearse` is the real run, except that it does not count (owner, 2026-12-22). The rules of the profile's own phase are enforced, mocks and auto-confirm refused, and the serial and inputs asked for, exactly as in that phase. The run is saved as `development`. One launch only, like rule 7.
   - The requested phase is saved in the run's `run_config.json`, which has the field today. No new column. Run details, the end-of-run line and the run status that MCP and the API return say "Rehearsal of production, saved as development".
   - An error: `--rehearse` with `--test-phase development`, and `--rehearse` when the run would be `development` anyway.
   - In `development`, `profile_id` is what tells runs apart; the phase says little there (owner, 2026-12-22).
   - Not called `--dry-run`: it powers real instruments and a real unit.
9. Everything that can be known at launch is checked once, before anything connects, and used by every site. All problems are listed together with the fix. A refused start is saved and shown in Runs. Listing tests is never refused.
10. The settings read at launch hold for the whole run.
11. Every run says which phase it is going to. Metrics can filter by profile. STDF export writes the real mode.

12. A phase can only have a requirement if every run saves the fact it checks, even when the requirement is off (owner, 2026-12-22). A rule turned on later can then find the earlier runs that broke it. No run flags and no new column.
    - The complete list of the phase's settings, defaults included, is saved in the run's `run_config.json`. Today only the written lines are.
    - A unit serial nobody gave stays empty; it is never filled with a made-up one.
    - Exception, to document: a reading saved without a limit can be found (`done`, limits empty), but not whether it came from `verify` or `measure`. Telling them apart would need a new field on every reading.
    - `bands_covered` can be redone from the part, station and instrument definitions each run saves; nothing redoes it today.

```yaml
# testerkit.yaml
phases:
  production:
    instruments_in_calibration: true
  characterization:
    files_committed: false
  golden:
```

## Why

- Every reader asks for a phase: yield, summaries, exports, the cloud, people reading the Parquet files. So the phase must be true on its own. A mark beside it has to be remembered by every reader.
- Relabelling kept the numbers clean but switched off production's checks on a real unit, and the run could still pass.
- Stopping before the first test loses no data, and it is the earliest moment the problem can be known.
- A `require:` list replaces the defaults, so a line left out weakens a phase silently.

- `verify_limit_configured` is a setting, not a fixed rule, so that test code does not change between phases (owner, 2026-12-22). In a characterization-type phase no limits exist yet: the same `verify` saves the reading without judging it. In production a missing limit is an error. Any phase without limits turns it off. `characterization` is only an example name and gets no default of its own, from the code or from `testerkit init` (owner, 2026-12-22: "Characterization is not special"; Y185). In `development` it is off like everything else: the reading is saved as `done` with a warning that names it, and suggests a similar name that has a limit. A project can turn it on for `development`.

## Open: from the second review, 2026-12-22 (not adopted unless a rule above says so)

Owner decisions:

1. A path that names every test of a sequence keeps its prompt steps (changes Y219).

For the metrics work, not phases: a unit passes only if it passes every sequence (issue 76; adopted 2026-11-27). A run a person stopped does not count in yield unless a reading had already failed (issue 78; owner, 2026-12-22), and the owner's two rules on records and counting, 2026-12-22, are in docs-redesign.md (decision log).

For the builder:

- Every requirement check reads the phase the run is saved in today (limits, spec links, calibration, bands, serials, required inputs, and the fixture question). A rehearsal needs the phase whose rules apply kept apart from the phase it is saved in. One missed check makes a rehearsal silently too lenient, so each gets a test. Every site of a multi-site run must be told.
- The launch page offers both choices, rehearse and `development`; it has no phase field today.
- Judge `all_steps_selected` from the sequence plan, not pytest's deselected count, before anyone is asked for a serial. It covers sweep values and any cause that is not a `skip:`.
- `build/sequence-selection` is in local `main` (checked 2026-12-22, `85c46816`), so a test path narrows the default sequence. Its message recommending `--no-sequence` must recommend `--test-phase development` instead when the run is for another phase.
- Calibration cannot be checked before connecting (contradicts rule 9). `files_committed` and `all_steps_selected` start on (exception to rule 5's last sentence).

## Accepted limits, to document

- A changed test file can stop a line. An unattended start then tests nothing until someone sees it.
- A sequence that fakes a fault on purpose cannot run as production.
- A station without git must turn `files_committed` off.
- Not seen: a fake written in Python (`MagicMock`), modules first imported inside a test, data files a test opens, drivers installed from outside the repository, code edited during a run.
- An unattended start without a serial number waits for one.
- A unit can be rehearsed until it passes and then run as production, which hides the first failure from production's first-pass yield. The rehearsals stay on record under the same serial.
- A rehearsal needs the hardware; with mocks, use `--test-phase development`.

## Replaces

- From 2026-12-22, never built: `run_flags` and its words, `refuse:`, `allow_flags:`, flags in the measurement summary key, and saving mocked runs as `development` (issues 45, 46).
- Y18 (demotion; a flag that differs from the profile's phase), Y44, Y124, Y152, Y185 (other names are now declared; `development` requires nothing), and the 2026-12-13 and 2026-12-14 rulings on reasons in the manifest and inline mocks in testerkit-server docs/48.
- Kept: Y50 (no reason field), Y193, Y205.

## Order to build

1. The committed test, shared by the check and `git_commit`.
2. The `phases:` settings and declared names. Converting a `require:` list writes `false` for each default it left out.
3. Stop instead of relabel, with `--rehearse`, the refused start in Runs, and the MCP and launch-page messages.
4. Metrics by profile, STDF mode.
5. Example 07, the factory template (its `pyproject.toml` turns mocks on), and the 16 test files that name another phase.

Steps 1 to 3 ship together. No file-format, cloud-table or old-data change is needed.

## Documentation, part of the work

Owner, 2026-12-22: "make sure it's that clear in documentation once it's developed". The feature is not finished until the docs are.

The owner approved the summary below as the level of clarity to match. The Phases page follows this order:

1. The definition: a phase is a stage in a product's testing, plus the rules a run must meet to count as that stage. A run that does not meet them does not start, or cannot pass.
2. Two kinds: `development`, where anything goes so nothing counts, and any name you choose, all treated the same. Open with this contrast.
3. What is always refused outside `development`: mocks and auto-confirm.
4. The settings table above, and "you write only what you want to change", with a short example.
5. Profile and phase together: the real run, `--rehearse` and `--test-phase development` side by side, with real output.
6. What a refused run looks like, with real output, and where to find it afterwards.
7. The reason beside each rule, above all why `verify_limit_configured` can be off (the same test code runs before limits exist).

Pages:

- New: Phases, in Fundamentals. Production runs links to it and does not explain it again.
- Drafts to change: Learn 8 and 9, Mock instruments, Operator prompts, Profiles, Serial numbers and calibration, Find flaky tests, Compare two runs.
- Published pages to change, at least: `reference/configuration.md`, `reference/cli.md`, `reference/overview/pytest-native.md`, `concepts/data/sessions.md`, `concepts/overview/tiers.md`, `integration/runtime/pytest-existing.md`, `how-to/configuration/mock-mode.md`, `how-to/execution/traceability.md`, `how-to/execution/limits.md`, `tutorial/04-limits.md`, `tutorial/07-real-instruments.md`, `tutorial/09-production.md`, the generated references, and the shipped skills. Search for `demot`, `stamped` and `require:` before closing.
- Checks: every example and output is run on the built code, and a reader who has not seen this design predicts the outcome of cases the page does not show.

## Left for their own designs

Invalidating a finished run, including whether it needs a status column that can change later, and a way to find such runs by these facts through the commands, screens and API (not checked today). A clearer name for `bands_covered`: the owner had to ask what it meant. Golden units (their own phase and profile work already), moving a run to another phase after it finished, saving whether a person or an agent started a run.

## How it was reached

Two designs written separately from one brief, a merge, then an independent attempt to break it. The switch to `development` and `all_steps_selected` came from the owner's questions afterwards; a second review attacked them, with its findings under Open. That review also covered a rehearsal report, which `--rehearse` replaced. `--rehearse` was checked against the code and stored data by its author only, not by an independent reviewer.
