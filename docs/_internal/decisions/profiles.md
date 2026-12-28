# Profiles, and which setting wins

**Y118 – One profile, one sequence.** A profile names at most one `sequence:`, and each key under
`steps:` is a step path in it (`rail`, or `call/rail` inside a call). A key that matches no step is
an error. *Why:* every key then means exactly one known step.
*Replaces the `sequences:` list of Y16 and Y18, and Y88 and Y89 where they differ.*

**Y79, Y218 (76), Y218 (94) – Which setting wins:** code, then sequence, then calling step, then
step, then profile, then command line; the later one wins. A profile beats the setting it is
equivalent to and nothing else: its top level beats the sequence's top level, its `steps.rail` beats
the step `rail`. *Why (owner):* "the profile WINS for EQUIVALENT SETTING. Not magic".

**Y79 – A named entry is replaced whole.** Under `limits`, `params` and `prompts`, entries that are
not named stay as they are, and `name: null` removes one. *Why:* half of an old limit joined to half
of a new one is a limit nobody wrote.

**Y74, Y94 – A profile's `params:` set the sequence's defaults.** A value given where the sequence is
called, or a sweep of that param, still wins.

**Y209 – A profile's `on_fail` replaces each sequence's own default,** called sequences included. A
step's own `on_fail` still wins.

**Y18 – A profile changes steps; it never adds or reorders them.** The sequence decides what runs.

**Y218 (60), Y218 (76) – A profile may skip a step, or un-skip one with `skip: false`.** Steps that
require a skipped step are skipped too, with the reason; it is not an error.
*Replaces the load error of Y18 and Y19.*

**Y119 – A profile's `sequence:` selects that sequence.** Order: `--sequence`, the profile, then
`default_sequence`. Two different answers are an error that names both.

**Y120, Y201 – A profile without a sequence may still set `steps:`,** for the tests of a plain pytest
run. The project's `default_sequence` then gives way; an explicit `--sequence` is an error.

**Y132, Y96 – A profile is never picked by itself.** Only `--test-profile` or `default_profile`
selects one; otherwise the run goes on without, with a tip. *Why:* "the only one there is" is a safe
guess for hardware, never for instructions.

**Y333 – `on_fail`, `on_error` and `timeout_seconds` at the top of a profile need a sequence.** A run that uses
the profile and has none stops before the first test and names the setting. With a sequence from anywhere,
such as `--sequence`, they apply. *Why:* they did nothing, without a message, and whoever writes
`on_fail: stop` relies on nothing running after a failure. pytest has its own `-x` for plain tests. Refusing
can be changed later without breaking a file. *Completes Y201 and Y320. Not built yet: #113.*

**Y97 – `--no-test-profile` and `--no-sequence` switch the project's defaults off** for one run.

**Y156 – The profile translates instrument roles** (`roles:`) when a sequence and a station use
different names. Equal names need nothing. *Why:* only the profile may know both.

**Y90 – `stations:` in a profile is a check, not a choice.** The wrong station is an error; left out
means any.

**Y73 – A profile may set `mock_instruments`; a sequence may not.** *Why:* a sequence must run
unchanged on real and on mocked hardware.

**Y7, Y17 – No `extends` and no facets.** Shared steps belong in the sequence, numbers that differ
per product in the part.

**Y127 – Every profile is a file in `profiles/`,** never inside `testerkit.yaml`.

**Y286 – New on the Profiles page asks which sequence the profile is for,** then opens it on that
sequence's page. Tests without a sequence join that choice when their editor is built. *Why:* a profile
is edited on top of its sequence, and someone who looks at the list must find how to make one.

**Y130 – No pytest options in TesterKit files,** except `marks:` on a step or a sequence. Project-wide
options go in pytest's own config, options for one run on the command line. *Why:* a profile's pytest
options were read too late to work. *Replaces Y92, Y128 and Y129.*

**Y131, Y146 – `marks:` in a file beat the decorator in the code.** `usefixtures` there is an error,
because pytest reads it before the file applies.
