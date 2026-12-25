# Phases

A phase is the stage of testing a product is in. A new power board, for example, goes through:

- **Development:** writing and debugging the test itself.
- **Characterization:** measuring how the design behaves, for example the 3.3 V rail over temperature. The limits may not exist yet, because this data is used to set them.
- **Validation:** checking the design against its specification, for example 3.3 V ± 3 %.
- **Production:** testing each board that is built.

These are examples. You might have EVT, DVT and PVT instead, or a phase for repairs. Only `development` is built in; you name the rest.

## Results by phase

The same test can run in every phase, but its results are used differently. A reading of 3.12 V in production means a board failed. In characterization it is data about the design. In development it may come from an unfinished test.

TesterKit saves the phase with each run, so that results from different phases can be kept apart. You can filter yield and other metrics by phase.

## Phase policies

The phase is only useful if every run in it meets the same conditions. A production result made with a simulated meter says nothing about the board.

So each phase has [policies](policies.md): what it requires of every run. For example, a phase can require a serial number. A run without one then asks for it or doesn't start.

**A phase you add starts with the [default policies](policies.md#default-policies) on.** You can turn any of them off, and turn on others. For instance, when you're characterizing boards you might not require limits, because you don't have any yet.

**`development` starts with none.** You can run an unfinished test, use simulated instruments and leave out the serial number. Once there are runs from another phase, the metrics leave development out unless you select it.

## Phase selection

You can name the phase when you start a run, or put it in a [profile](profiles.md): a named set of settings for a run, such as its limits and its phase. Selecting the profile then selects the phase.

## Default phase

If nothing names a phase, the run is `development`, so a run without a phase is never saved as production.

## Related pages

- [Policies](policies.md): what each one checks, and why.
- [Set up a phase](../../how-to/execution/set-up-a-phase.md): declare a phase, choose its policies, and rehearse a production run.
- [Profiles](profiles.md): keep a phase, a sequence and its limits together under one name.
