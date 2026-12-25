# Phases

A phase is a stage in a product's life where you test it for a particular reason. Take a new power board:

- **Development:** the first boards are on your desk and you're still writing the test. Half the readings are wrong because a probe slipped.
- **Characterization:** the test works. You measure 20 boards, hot and cold, to learn what the 3.3 V rail really does. There are no limits yet, because you're finding out what they should be.
- **Validation:** you check the design against its datasheet, which says 3.3 V ± 3 %.
- **Production:** you test every board you build, to catch the bad ones before they ship.

You may call these EVT, DVT and PVT, or something else. The names are yours. TesterKit gives special meaning only to `development`.

## Why the phase matters

All four stages can run the same test and measure the same rail. What differs is what a result means. A reading of 3.12 V might be:

- in development, a slipped probe
- in characterization, something you learned about the design
- in production, a bad board

Mix them, and your production yield includes every slipped probe. So TesterKit saves the phase with each run, and you can look at each stage on its own.

## Each phase has policies

A label isn't enough. Someone could mark a run `production` after using a simulated meter, and it would look as good as the rest.

So each phase has [policies](policies.md): things that must be true for a run to belong to that phase. One policy is that the unit's serial number is known, so you can find its results if it comes back. TesterKit checks it for you: a production run without a serial number either asks for one or doesn't start.

**Every phase except `development` starts with the same five policies turned on.** They're called the [default policies](policies.md#the-default-policies). You can turn each one off for a phase, and turn on others. Characterization usually turns one off: the need for limits, because you don't have any yet.

**`development` has no policies turned on.** You can run a half-finished test, with simulated instruments and no serial number, and nothing stops you. In return, those runs don't mix with the results that matter: once you have runs from another phase, the metrics leave development out unless you ask for it.

## How a run gets its phase

You can name the phase each time you start a run, but on a production line somebody will forget. So you usually put it in a [profile](../../how-to/execution/profiles.md): a named set of choices for a run, such as which steps, which limits and which phase. The operator picks "Production line", and the phase comes with it.

If nothing names a phase, the run is `development`. A run you forgot to label can't slip into your production numbers.

## Next

- [Policies](policies.md): what each one checks, and the problem it prevents.
- [Set up a phase](../../how-to/execution/set-up-a-phase.md): declare a phase, choose its policies, and rehearse a production run.
- [Profiles](../../how-to/execution/profiles.md): keep a phase, a sequence and its limits together under one name.
