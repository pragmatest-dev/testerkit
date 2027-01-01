# Sequences and steps

**S1, S2 – A test is loose and reusable; a sequence holds the settings of each step.** The same test
in two sequences, or twice in one, is two steps with their own settings.

**Y14, Y15 – A sequence is a YAML file in `sequences/`,** run with `--sequence` or as
`default_sequence`. No other file sits beside a test to configure it.

**Y29, Y30 – A plain pytest run without a sequence is allowed and counts.** One friendly line at the
start says so. TesterKit never picks a sequence by itself.

**Y75, Y218 (185) – A step is one of `test:`, `action:`, `sequence:` or `prompt:`.** An `action:` is
code that is not meant to judge. A sequence never judges: its outcome is the worst of its steps.

**Y76 – A step has a name you write,** unique in its sequence. `requires:`, profiles and results all
use it.

## Values

**Y21, Y54, Y161 – A sequence's `params:` are its interface.** A caller sets only what is declared
there and never reaches inside. A test argument gets its value only from its own step: a constant or
`{param: name}`. No value and no default is an error. *Why:* the same name in two tests does not
mean the same thing.

**Y12, Y6 – `sweeps:` works the same on a sequence, a call and a step.** Names in one layer are
paired; separate layers multiply.

**Y192, Y218 (193) – The same name in `params:` and `sweeps:` is legal.** At one level the sweep
wins. A fixed value set in a stronger place replaces a sweep from a weaker one, for that name only.
*Replaces the error of Y13.*

**Y47 – The test's signature says who loops.** A test that takes `vectors` runs once and loops itself;
any other test runs once per vector.

**Y111, Y161 – Defaults at the top of a sequence apply to its own steps,** never to a sequence it
calls. A limit there judges the steps that measure its name and gives no step a pin (Y393).

## Going on or stopping

**Y193, Y218 (190) – `on_fail` is `continue` by default, `on_error` is `stop`,** in every phase.
Failed means measured and outside the limit; errored means no verdict was possible. *Why:* a failed
reading is a result and the next ones are still worth taking; after an error nobody knows what state
the bench is in. *Replaces Y188 and the single key of Y75.*

**Y187 – Each level decides from its own steps.** A call is a step whose result is the called
sequence's result. *Replaces `propagate` in Y158.*

**Y214, Y218 (201) – `on_fail: stop` on a sweep stops at the first failing vector,** also in a loop
over `vectors` in the test.

**Y218 (199) – A step that failed and also errored** stops the run if either setting says `stop`.

**Y218 (185) – `setup:` and `cleanup:` sit beside `steps:`.** Cleanup runs after a failure, an error
or a stop, and every cleanup step runs. *Why:* the unit and the bench must be left safe.

**Y259 – The list between `setup:` and `cleanup:` is `main:`; `steps:` means the same.** Both work in any
sequence, without a warning; both in one file is a validation error, in the schema too. Docs and screens use `steps` when it is the only list, and `main` beside the
other two. *Why:* all three lists hold steps.

**Y267 – The sequence editor lists the likely actions:** functions that use an instrument or a fixture, and
those a sequence already runs as an action. A search finds the rest. *Why:* nothing in the code marks an
action, and helper functions would fill the list.

**Y19, Y162 – `requires:` is met only by a step that passed or is done, in this run.** Otherwise the
step is skipped, with the reason. Requiring a later step is an error.

**Y332 – A sequence may list the products it is for with `parts:`,** the same key as in a fixture (Y100).
Left out, any product is allowed. With another product the run stops before the first step and names both. A
variant built on a listed part with `base:` is allowed. A run that knows no product goes ahead with a
warning. *Why:* a sequence for a sensor ran on another board and passed when its limits happened to fit,
and a small bench often has no fixture file to stop it.

**Y218 (192) – `timeout_seconds` on a step limits one attempt at one vector.** None unless set. Running out is
an error. Waiting for a person or an instrument does not count.

**Y320 – `timeout_seconds` limits what it is written on.** At the top of a sequence it limits the whole
sequence, setup included; on a step that calls a sequence, each pass of the called one. The value on the
call comes before the one in the called file, and a profile's before the sequence's. When the time is up, the running step is errored, the rest does not start, and cleanup runs without this
limit (Y238). There is no default for all steps. *Why (owner):* a limit on a sequence reads as "this
sequence will timeout after", and "Steps are so very distinct". Completes Y218 (192).
**Y409 – A missing value stops a run only if a step that is going to run needs it (2026-12-30).** A
param declared without a value (`supply:`, or `null`, which YAML cannot tell from it) is one that has to
be given: by a call's `params` or `sweeps`, a profile, or a loop of the sequence. Setup, cleanup and
required steps are steps that are going to run. The same holds for a test argument that gets no value
(Y21). The run stops before its first step and before an instrument is connected. `validate` passes the
file with a note; a call that leaves the value out is noted in the caller's file (#267). An empty value on
a call does not take the called default. `--collect-only` runs nothing, so it lists every step and warns. *Why:* a partial
run must not be refused for a value it does not use.

## Running part of a sequence

**Y137, Y219 – Test paths, `-k` and `-m` narrow the sequence;** they never turn it off or change its
order. What the chosen steps require, and `setup:` and `cleanup:`, still run. A test that is not in
the sequence is an error that names `--no-sequence`. *Why:* editors pass paths, and those runs
silently lost their limits.

**Y220 – A step answers to its test and to its own id** (`sequences/flow.yaml::rail`). The id also
picks the sequence.

**Y138, Y149 – Every step of the sequence is in the results,** also those left out or never reached,
with the reason; so is every vector that never ran.

## In the data

**Y210 – `step_target` says what code the step runs,** the same on all its vectors, without pytest's
brackets.

**Y147 – `step_message` holds the one reason a step ended as it did.** Empty for passed and failed.

**Y142 – A step's `description:` is shown with the configuration, never with results.** *Why:* it may
have changed since the run.
