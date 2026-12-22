# Phases: the design

**Adopted by the owner 2026-12-22. Not built. Not in the decision registry yet.**

A phase is which set of results a run belongs to. A run is saved in the phase it asked for, or it does not start.

## Words

- **Phase:** which set of results a run is saved in. Totals never mix phases.
- **Profile:** the limits, steps and settings a run uses, and the phase they are meant for.
- **Requirement:** a condition a phase insists on, such as calibration.
- **`development`:** the default phase, and the place for anything that should not count.

## Rules

1. A run is never relabelled. When no phase is asked for, by flag, launch request, environment or profile, it is `development`. That includes a results client that sends none.
2. Outside `development`, a run with a mock of any kind (whole run, one role, a test's, sequence's or profile's `mocks:`) or with auto-confirm on does not start. This is fixed, not a setting.
3. Outside `development`, the test files must be committed. `files_committed: false` under a phase turns this off; its totals then say how many runs had uncommitted files.
4. Committed means: no file git tracks in the repository differs in content, every repository file the run loaded is tracked, and the run uses no inline sequence or profile. Notes, exports, caches and virtual environments do not matter. No git means not committed. The `-dirty` mark on `git_commit` uses the same test.
5. Requirements are yes/no settings under a phase. A line left out keeps its default; a phase with nothing under it (`golden:`) is valid. The defaults of the seven existing requirements do not change. A requirement added in a later version starts switched off.
   | Setting | `development` | others |
   |---|---|---|
   | `verify_limit_configured` | on | on |
   | `unit_serial_recorded` | off | on |
   | `required_inputs_recorded` | off | on |
   | `files_committed` (new) | off | on |
   | `all_steps_selected` (new) | off | on |
   | `fixture_serial_recorded` | off | off |
   | `instruments_in_calibration` | off | off |
   | `measurements_linked_to_spec` | off | off |
   | `bands_covered` | off | off |

   `all_steps_selected` (owner adopted 2026-12-22, issue 75): a run whose sequence had steps left out for that launch, by `-k`, `-m` or a test path, does not start, and the steps are named. A `skip:` written in the sequence or profile is allowed. Without a sequence it does not apply.
6. Phases other than `development` are named under `phases:` in `testerkit.yaml`. An unknown name stops the run and offers the nearest one. The results client warns.
7. `--test-phase development` works with a profile meant for another phase. The profile gives the settings; `development` gives the rules and the place the run is saved. It is the only phase a profile can be switched to, and only for one launch: a typed flag or a launch request, never a file or an environment variable.
8. Such a run is a rehearsal. The requirements of the profile's own phase are checked and reported at the end ("As production, this would not have run: ..."). They do not stop it. The last line says it is not a production record.
9. Everything that can be known at launch is checked once, before anything connects, and used by every site. All problems are listed together with the fix. A refused start is saved and shown in Runs. Listing tests is never refused.
10. The settings read at launch hold for the whole run.
11. Every run says which phase it is going to. Metrics can filter by profile. STDF export writes the real mode.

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

- `verify_limit_configured` is a setting, not a fixed rule, so that test code does not change between phases (owner, 2026-12-22). In a characterization-type phase no limits exist yet: the same `verify` saves the reading without judging it. In production a missing limit is an error. Any phase without limits turns it off. `characterization` is only an example name and gets no default of its own, from the code or from `testerkit init` (owner, 2026-12-22: "Characterization is not special"; Y185). `development` keeps it on: there a missing limit is usually a typo.

## Accepted limits, to document

- A changed test file can stop a line. An unattended start then tests nothing until someone sees it.
- A sequence that fakes a fault on purpose cannot run as production.
- A station without git must turn `files_committed` off.
- Not seen: a fake written in Python (`MagicMock`), modules first imported inside a test, data files a test opens, drivers installed from outside the repository, code edited during a run.
- An unattended start without a serial number waits for one.

## Replaces

- From 2026-12-22, never built: `run_flags` and its words, `refuse:`, `allow_flags:`, flags in the measurement summary key, and saving mocked runs as `development` (issues 45, 46).
- Y18 (demotion; a flag that differs from the profile's phase), Y44, Y124, Y152, Y185 (other names are now declared), and the 2026-12-13 and 2026-12-14 rulings on reasons in the manifest and inline mocks in testerkit-server docs/48.
- Kept: Y50 (no reason field), Y193, Y205.

## Order to build

1. The committed test, shared by the check and `git_commit`.
2. The `phases:` settings and declared names. Converting a `require:` list writes `false` for each default it left out.
3. Stop instead of relabel, with the rehearsal report, the refused start in Runs, and the MCP and launch-page messages.
4. Metrics by profile, STDF mode.
5. Example 07, the factory template (its `pyproject.toml` turns mocks on), and the 16 test files that name another phase.

Steps 1 to 3 ship together. No file-format, cloud-table or old-data change is needed.

## Documentation, part of the work

Owner, 2026-12-22: "make sure it's that clear in documentation once it's developed". The feature is not finished until the docs are.

The owner approved the summary below as the level of clarity to match. The Phases page follows this order:

1. One sentence: a phase is which set of results a run belongs to; a run is saved in the phase it asked for, or it does not start.
2. Two kinds: `development`, and any name you choose, all treated the same.
3. What is always refused outside `development`: mocks and auto-confirm.
4. The settings table above, and "you write only what you want to change", with a short example.
5. Profile and phase together, with the rehearsal command and its real output.
6. What a refused run looks like, with real output, and where to find it afterwards.
7. The reason beside each rule, above all why `verify_limit_configured` can be off (the same test code runs before limits exist).

Pages:

- New: Phases, in Fundamentals. Production runs links to it and does not explain it again.
- Drafts to change: Learn 8 and 9, Mock instruments, Operator prompts, Profiles, Serial numbers and calibration, Find flaky tests, Compare two runs.
- Published pages to change, at least: `reference/configuration.md`, `reference/cli.md`, `reference/overview/pytest-native.md`, `concepts/data/sessions.md`, `concepts/overview/tiers.md`, `integration/runtime/pytest-existing.md`, `how-to/configuration/mock-mode.md`, `how-to/execution/traceability.md`, `how-to/execution/limits.md`, `tutorial/04-limits.md`, `tutorial/07-real-instruments.md`, `tutorial/09-production.md`, the generated references, and the shipped skills. Search for `demot`, `stamped` and `require:` before closing.
- Checks: every example and output is run on the built code, and a reader who has not seen this design predicts the outcome of cases the page does not show.

## Left for their own designs

Golden units (their own phase and profile work already), moving a run to another phase after it finished, saving whether a person or an agent started a run.

## How it was reached

Two designs written separately from one brief, a merge, then an independent attempt to break it. The switch to `development` and the rehearsal report came from the owner's questions afterwards, as did `all_steps_selected`. None of the three has been through that review.
