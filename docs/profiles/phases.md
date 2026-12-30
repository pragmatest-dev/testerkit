# Phases

A phase is the stage of testing a product is in. A new power board, for example, goes through:

- **Development:** writing and debugging the test itself.
- **Characterization:** measuring how the design behaves, for example the 3.3 V rail over temperature. The limits may not exist yet, because this data is used to set them.
- **Validation:** checking the design against its specification, for example 3.3 V ± 3 %.
- **Production:** testing each board that is built.

You might have EVT, DVT and PVT instead, or a phase for repairs. You name the phases yourself, except [`development`](#development-phase), which is built in.

## Results by phase

The same test can run in every phase, but its results are used differently. A reading of 3.12 V in production means a board failed. In characterization it is data about the design. In development it may come from an unfinished test.

TesterKit saves the phase with each [run](../runs/runs.md), the results of testing one unit once, so that results from different phases can be kept apart. You can filter yield and most other [metrics](../analysis/metrics.md) by phase. If you don't, they leave `development` out as soon as the data you're looking at includes measurements from another phase.

## Phase policies

Results within a phase can only be compared if its runs met the same conditions. A production result made with a [mock](../stations/mocks.md) meter, which returns preset values, says nothing about the board.

So a phase can have [policies](policies.md): a policy is one thing the phase requires of every run. For example, a phase can require a serial number. If you start a run without one, TesterKit asks for it, and doesn't start the run until it has one.

**A phase you add starts with the [default policies](policies.md#default-policies) on,** such as a serial number for the unit and a limit for each reading a test checks. You can turn any of them off, and turn on others. For instance, when you're characterizing boards you might not require limits, because you don't have any yet.

## Development phase

`development` is the place for a test solution that isn't finished. While you write one, pieces are missing: the serial number, a limit, an instrument, a commit. You need to change something and run again at once, so nothing is required of these runs.

So `development` differs from the phases you add:

- **It is built in, and the default.** If nothing names a phase, the run is saved as `development`. The first `pytest` run needs no setup.
- **It starts with no policies.** You can turn some on, one by one.
- **It allows mocks and auto answers,** because it starts with no policies. A phase you add [refuses both](policies.md#mocks-and-auto-answers) until you say otherwise.
- **Its results are kept apart.** Metrics [leave it out](#results-by-phase) once there are measurements from another phase, so an unfinished test doesn't lower the yield.

A run is never moved to `development` because something is missing. It is saved in another phase only when you or the profile asked for that phase, and then it meets the policies or doesn't start.

## Phase selection

You can name the phase when you start a run, or put it in a [profile](profiles.md): a named set of settings for a run, such as its limits and its phase. Selecting the profile then selects the phase.

If you name one phase and the profile another, the run doesn't start. The exception is `development`: you can choose it for a single run, [in place of the profile's phase](rehearsals.md#development-override).

A [rehearsal](rehearsals.md) is a run that meets all of a phase's policies and doesn't count, by your choice. Use one to try a station after maintenance, a new test release before it goes live, or an operator on a live line. A `development` run doesn't count either, but it doesn't have to meet the policies. [When to rehearse](rehearsals.md#when-to-rehearse) has more cases.

A phase needs no entry to run. A name that [`testerkit.yaml`](../reference/project-file.md) doesn't list has the default policies, and the start of the run says that it isn't listed, with the nearest listed name. [List the phase](set-up-a-phase.md) to change its policies.

## Related pages

- [Policies](policies.md): what each one checks, and why.
- [Set up a phase](set-up-a-phase.md): list a phase and choose its policies.
- [Profiles](profiles.md): keep a phase, limits and other settings together under one name.
- [Rehearsals](rehearsals.md): when to try a phase's policies with a run that doesn't count.
