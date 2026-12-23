# How far to trust a result

Board PB-0050 passed. Its 3.3 V rail may be anywhere within ±1%, so from 3.267 to 3.333 V, and the meter read 3.330 V. Can you ship it?

TesterKit compares the reading with the limit. It doesn't know how good the reading is. That judgement is yours.

> **Draft note, remove before publishing.** Checked against `integrate/docs-check` (`f16d659a`), run 2026-12-23. The bench numbers are worked examples. The guardband limits come from a run.

## A pass covers only what was tested

**Passed** means that every reading that was judged was inside its limit, at the conditions you set, on that bench. It says nothing about:

- **what no step tests.** If nothing measures ripple, a board with bad ripple passes.
- **[conditions](what-makes-results-comparable.md#the-same-conditions) you didn't visit.** This rail was measured at room temperature, not at 60 °C.
- **readings nobody judged.** They're saved as [done](outcomes.md).
- **steps that were left out.** The run lists them as skipped or [never ran](outcomes.md#steps-that-never-ran).

TesterKit shows you the last two. Only you can know the first two. And a pass speaks for one sequence, not for [the whole unit](what-makes-results-comparable.md#one-passed-sequence-isnt-a-passed-unit).

## The meter can be wrong both ways

Say the meter is a handheld one, good to ±0.5% of the reading. That is about 17 mV here.

| It reads | The rail may really be | TesterKit says | The mistake |
|---|---|---|---|
| 3.330 V | 3.313 to 3.347 V | passed | A bad board may ship |
| 3.340 V | 3.323 to 3.357 V | failed | A good board may be rejected |

In the middle of the range the error doesn't matter. Near a limit, it can decide the result.

## Is the meter good enough for this limit?

Compare the tolerance with the meter's error. The rail may move 33 mV and the meter may be off by 17 mV, so the ratio is 2 to 1. A common minimum is 4 to 1. A bench meter good to 0.01% is off by 0.3 mV, which makes it 100 to 1.

Take the error from the meter's datasheet, and use the figure it guarantees. A **typical** figure is only what most meters do. Many digits on the display don't help either: they show small steps, not how close the reading is to the truth.

If the handheld meter is all you have, pull the limit in with a [guardband](../build-tests/limits.md#allow-for-the-meters-error). `guardband_pct: 50` takes 16.5 mV off each end, about the meter's error:

```text
v_rail = 3.33 V fails limit 3.2835 ≤ v_rail ≤ 3.3165 V
```

Fewer bad boards ship, and more good ones are rejected. Only a better meter reduces both mistakes. [Where a limit comes from](where-a-limit-comes-from.md#the-promise-and-the-test) has the other reasons for a margin.

TesterKit doesn't work out this ratio, and a station that [matches a part](../set-up-the-bench/instrument-definitions.md) isn't a promise of 4 to 1. To go deeper, Fluke's [Guardbanding With Confidence](https://media.fluke.com/40e46c37-99ea-4458-a708-b2e600430ec7_original%20file.pdf) compares ways to choose a guardband, and [JCGM 106](https://www.bipm.org/documents/20126/2071204/JCGM_106_2012_E.pdf) has the theory.

## Where the reading is taken

A perfect meter can still measure the wrong place. Load the rail with 1 A through wires and contacts of 40 mΩ in all, and they drop 40 mV. If the meter sits at the load's end, a rail that is 3.300 V at the board's pin reads 3.260 V, and a good board fails. As contacts wear, the error grows.

Measure at the pin, through separate wires that carry no load current ([four-wire sensing](https://en.wikipedia.org/wiki/Four-terminal_sensing)). With a [fixture file](../set-up-the-bench/fixtures-and-wiring.md), TesterKit saves which pin and connection a reading came through. It doesn't correct for the wires.

## What calibration tells you

Calibration compares the meter with a better reference, on one day. It doesn't tell you that:

- **the meter is good enough.** A ±0.5% meter in calibration is still a ±0.5% meter.
- **the wires and contacts are good.** They weren't at the lab.
- **nothing has happened since.** If the meter comes back out of tolerance, every reading since its last good calibration is in doubt. Testing [a unit you know](../run-and-operate/when-a-unit-fails.md#find-out-if-its-the-bench) every morning shows a problem sooner.

TesterKit [checks the date](../set-up-the-bench/serial-numbers-and-calibration.md) and saves it with the run, so you can [find the units that meter tested](../run-and-operate/traceability.md#one-bad-meter).

## Do two stations agree?

Another board, PB-0051, reads 3.318 V on bench 1 and 3.336 V on bench 2, every time. It passes on one and fails on the other.

Each bench has its own meter, wires and contacts, so each has its own error. To see the difference, run the same few boards on both, several times each. **Stations** on the [Measurements](../analyze-results/explore-measurements.md#ask-other-questions) screen puts the benches side by side. To learn which one is right, measure the pin with a better meter. NIST describes [a full study](https://www.itl.nist.gov/div898/handbook/mpc/section4/mpc4.htm).

## Repeating until it passes

A board whose rail sits exactly on the limit passes about half the time. Give it three tries, and the chance that all fail is ½ × ½ × ½, or 1 in 8. **Seven of eight such boards pass.** Good boards don't need the extra tries, so mostly doubtful ones gain from them. [Find flaky tests](../analyze-results/find-flaky-tests.md#work-out-why) helps you tell a doubtful board from a doubtful test.

Repeat for a reason you can name, such as a reseated contact or a meter that didn't answer, and decide how often [before you see the result](https://www.qualitymag.com/articles/99937-pass-fail-or-test-again-the-hidden-risk-behind-borderline-production-results). A [retry](../build-tests/retries.md) can be limited to tests that errored, which gave no verdict at all.

The last attempt of a retry decides. TesterKit saves them all, but doesn't stop you from [testing again](../run-and-operate/when-a-unit-fails.md#test-it-again).

WAITS: Y224. Limiting a retry to errored tests (`when: errored`) is on `integrate/docs-check`, not in a release yet.
