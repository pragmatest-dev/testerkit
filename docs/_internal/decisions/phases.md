# Phases

The full design, with the reasoning behind each rule, is
[phases-design.md](../explorations/phases-design.md) (Y223).

**Y223 – A phase is a stage in a product's testing plus the rules a run must meet to count as that
stage.** A run is saved in the phase it asked for, or it does not start. It is never relabelled.
*Why:* yield, exports and the cloud all ask for the phase, so it must be true on its own.
Relabelling switched off production's checks on a real unit, and the run could still pass.
*Replaces the demotion rules of Y18, Y44, Y124 and Y152.*

**Y223, Y185, Y245 – `development` is the only phase name the framework knows.** It is the default, it
requires nothing, and nothing in it counts. Every other name is the user's choice, treated the same,
and needs no entry in `testerkit.yaml` to run.
*Why:* `characterization` or `production` are examples, not special cases; people use phases and
sequences as they wish. *Y245 replaces "an unknown name stops the run" in Y223. Not in `main` yet:
it is on `build/yield-by-sequence`.*

**Y223 – Requirements are yes/no settings under a phase;** a line left out keeps its default. On by
default outside `development`: `verify_limit_configured`, `unit_serial_recorded`,
`required_inputs_recorded`, `files_committed`, `all_steps_selected`. A requirement added later
starts off. *Why:* the old `require:` list replaced the defaults, so a forgotten line weakened a
phase silently.

**Y270 – Mocks and automatic answers are policies like the others,** `require_real_hardware` and
`require_operator_answers`. They are on by default in the phases a project adds, and a phase can turn
either one off. *Why:* a rule that nothing could turn off was a hidden assumption about `development`.
*Replaces "no setting allows it" in Y223. Not built yet: #285.*

**Y270 – Every policy is named `require_` and the thing required.** On by default in an added phase:
`require_unit_serial`, `require_inputs`, `require_limits`, `require_committed_files`,
`require_all_steps`, `require_real_hardware`, `require_operator_answers`. Off:
`require_fixture_serial`, `require_calibration`, `require_spec_links`, `require_band_coverage`.
*Why:* the old names followed four different patterns. *Renames the settings of Y223 and Y202. Not
built yet: #285. Three of these names are replaced by Y352: `require_uut_serial_number`,
`require_fixture_serial_number`, `require_characteristics`.*

**Y285 – `require_operator_answers` accepts only a value that a person named:** `operator` and
`agent_relayed` (Y280), at a prompt and at the start of a run. Auto answers and an agent's own values are
refused. There is no other rule for agents: where the policy is off, as in `development` by default, an
agent may choose values, also on real instruments, and they are saved as `agent`. A project that wants
the protection in `development` turns the policy on there. *Why (owner):* it is "a real good policy
lever", and nothing is on by default in `development` (Y270). *Replaces the fixed rule for agents on real
instruments in Y218 (86).* Not built yet: #285, #250.

**Y270 – `development` differs only by its defaults: every policy starts off.** What a run must meet
never depends on the name `development` itself. The name stays the default phase, the one phase a profile can be switched to
for a launch, and what metrics leave out.
`testerkit init` writes nothing about it. *Why:* it is the place for a test solution that still misses
pieces, where fast changes matter most. *Not built yet: #285.*

**Y223 – Two ways to run a production profile without it counting.** `--test-phase development`
runs its settings without its rules and saves the run as `development`. `--rehearse` keeps its
rules (Y292). Both for one launch only, never from a file. *Why:* a profile must be testable while
it is being written.

**Y292 – A rehearsal is saved as the phase it rehearsed, with `run_rehearsal: true` (Y305).** `test_phase` always
names the phase whose policy the run met; a run counts only if it is not `development` and not a
rehearsal, decided by one helper. `run_rehearsal` is set at run start, is on every table that carries
`test_phase`, and joins the summary keys; a rehearsal is not a yield attempt; with `development` it is
refused. *Why:* the phase must say which policy ran, and test formats keep phase and purpose apart
(STDF `TEST_COD`, `MODE_COD`). *Replaces "where rehearsals are saved" in Y270, "both save the run as
`development`" in Y223, and "no new column" for this fact in phases rules 8 and 12.*

**Y251 – The launch form offers the same choices:** the profile's phase (the default), a rehearsal,
or `development`. *Amends Y218 (37).*

**Y223 – A requirement may only check a fact that every run saves,** also when the requirement is
off. *Why:* a rule turned on later can then find the earlier runs that broke it. For the same reason
a serial nobody gave stays empty.

**Y223 – A rule nobody could check has not been met.** `measurements_linked_to_spec` or
`bands_covered` with no part selected: the run does not start.

**Y50 – No field for why a run is in `development`.** *Why:* the saved mocks, commit and run
settings already say it.

**Y93 – Phase rules live once, in `testerkit.yaml`,** for the whole project. A profile picks the
phase and cannot change its rules.

**Y202 – Required inputs are declared once; the phase decides whether a run must have them.** All or
none (`required_inputs_recorded`). When it is off they are not asked for, and a value given anyway
is still saved.

**Y218 (6) – `instruments_in_calibration` judges only the real instruments the run uses.**
*Narrows Y124.*

**Y351 – An instrument that a test asks for by name meets the same calibration policy (2026-12-29).** With
`instrument("dmm")`, an instrument that fails `instruments_in_calibration` errors the step before the test gets
it, and the run stops, as for one taken as an argument. *Why:* the unit was measured with the same overdue
meter either way, and a warning let it pass. *Replaces* the exception that gave only a warning.

**Y205 – The results client only labels a run with its phase;** nothing is enforced. *Why:* the
steps already happened somewhere else.

**Y260 – Each thing a phase asks of a run is called a policy;** a phase has policies, and the set has no
name of its own. Not "requirement" or "rule". *Why:* each one is a named setting that is turned on or off by
itself. *Not built in the messages yet: #219.*

See also: limits left out per phase (Y124) in [limits](limits.md), what a run counts in (Y229) in
[execution](execution.md), and `on_fail` (Y193), which no phase changes, in
[sequences](sequences.md).
