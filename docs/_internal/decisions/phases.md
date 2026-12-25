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

**Y223 – Outside `development`, a run with any mock or with auto-confirm on does not start.** No
setting allows it.

**Y223 – Two ways to run a production profile without it counting.** `--test-phase development`
runs its settings without its rules. `--rehearse` keeps its rules. Both save the run as
`development`, for one launch only, never from a file. *Why:* a profile must be testable while it
is being written.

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

**Y205 – The results client only labels a run with its phase;** nothing is enforced. *Why:* the
steps already happened somewhere else.

**Y260 – Each thing a phase asks of a run is called a policy;** a phase has policies, and the set has no
name of its own. Not "requirement" or "rule". *Why:* each one is a named setting that is turned on or off by
itself. *Not built in the messages yet: #219.*

See also: limits left out per phase (Y124) in [limits](limits.md), what a run counts in (Y229) in
[execution](execution.md), and `on_fail` (Y193), which no phase changes, in
[sequences](sequences.md).
