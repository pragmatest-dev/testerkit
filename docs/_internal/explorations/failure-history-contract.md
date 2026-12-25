# Failure history: build contract (decisions A4 and A8)

Branch `build/failure-history`, from `build/fixes-080`. Scope: the chat version. Not in scope: the widget,
a CLI command, a button on the run page, new events or stored fields.

Choices marked (c) were made by the coordinator where A8 is silent; the owner can change them.

## Replaced 2026-12-22: evidence, not causes

**Owner adopted ("Sure"): the tool gives the evidence table and the chance check, and leaves naming the cause to the
agent.** The sections on control limits, causes and next checks below are history, kept for the reasons in them.
The call, its arguments, the error cases and which readings are compared are unchanged.

Why: the cause rules were tuned on made-up failures. On fault types they had not been tuned on they named a wrong
cause in 1,742 of about 2,800 cases (62%). The owner: "it's a game of finding the important variable and agents are
good at pattern recognition". In a sealed study (24 cases invented by a separate agent, scored by another by rules
fixed in advance) agents reading plain tables were right on 24 and 23 of 24; a one-variable statistic on 8. On an
earlier set with weak effects, fewer runs and blanks, agents were right on 10 and 11 of 20, so weak patterns stay
"suspected" until a test confirms them. The setter, solvers and scorer were the same model, and the agents had tidy
tables rather than this tool's output.

What it returns for each reading: `table` (CSV, every variable that changed), `patterns` (one variable at a time, with
`chance`), `always_together`, `never_changed`, `never_recorded`, `same_run`, `summary`. Details in
`docs/how-to/overview/mcp-integration.md`. A column with blanks is never folded into another one. `chance` counts
shuffles in which any variable does as well, so it already allows for how many variables were tried; on 200
histories with no cause it was under 5% in 12.

**Checked through the tool itself (2026-12-22).** Fresh Claude Code sessions with only TesterKit's tools, scored blind.
The 24 sealed cases: 19 right, 5 partly (agents given the plain files: 24 and 23). The five leaned towards seeing too
much, so the `testerkit-debug` skill now says to stop when nothing stands out. Old against new wording on 16 new cases,
one session per case and wording:

| | Old wording | New wording |
|---|---|---|
| No cause (7) | 0 right, 5 partly, 2 wrong | 5 right, 1 partly, 1 wrong |
| Strong cause (6) | 6 right | 6 right |
| Weak cause (3) | 2 partly, 1 wrong | 2 missed, 1 wrong |

The price of fewer false leads is silence about weak causes. No high-confidence answer was wrong with either. Small
numbers: treat the direction as the finding, not the figures. Cases and answers are outside the repo.

Two numbers are choices, not findings: 150 readings (the result has to fit an agent's context; the rest are counted)
and 200 shuffles.

## What it does

One call answers "why did this reading fail?" (or looks at a reading that passed): the history, every cause
still possible with evidence for and against, a likely cause only when the data supports it, and the next
check. TesterKit never calls a model.

- MCP tool `testerkit_diagnose(run_id, measurement_name=None, project=None)` (c: name). Read-only hint.
- `GET /api/runs/{run_id}/diagnosis?measurement_name=`: same function, same object.
- Code: `src/testerkit/analysis/diagnosis.py`. A pure `diagnose_reading(...)` over rows already read, and one
  loader that reads through the public query classes.
- With no `measurement_name`: every failed reading of the run (final attempts). With one: that measurement at
  every condition, passed or failed. Nothing to report is a plain message, not an error. An unknown run is a
  404 / the usual tool error.

## The history of one reading

Earlier and later finalized readings of the same measurement: same part number, measurement name,
characteristic, pin, input set (same conditions) and test phase. **Any step** when the measurement has a
characteristic (c: an agent's one-off sweep is stored under another step name); the same step otherwise.

**Replaced:** always the same step. A measurement's identity is step + name + characteristic ID + pin (owner,
2026-11-17, testerkit-server `docs/48`), the identity the measurement queries take (`MeasurementIdentity`).
A bench is `station_definition`, never the hostname: two benches can share one computer.

- `unit_history`: this serial's other readings, oldest first (run, time, bench, value, outcome).
- `benches`: per bench, its other units' readings, oldest first, and which are outside the limits below.
- `population`: number of other units, how many failed.
- `same_run`: this measurement's readings at the run's other conditions, with limit and nominal. This is all a
  first unit has.

## Control limits

One reading per other unit: its first. Limits are mean +/- t * s * sqrt(1 + 1/n), with t the two-sided 99.73%
point for n - 1 degrees of freedom: the usual 3-sigma limits, widened for the number of units (c). With few
units they are so wide that nothing is flagged, so there is no minimum count to choose. Fewer than two units,
or no spread at all, gives no limits. No new dependency.

"Outside" always means outside the limits of units measured on OTHER benches. With no other bench there are no
such limits.

## Causes

Always all six, each `possible`, `likely` or `less_likely`, with `evidence_for` and `evidence_against` as
sentences that carry the numbers: `unit`, `contact` (contact or leads at this one reading), `bench`, `batch`,
`design`, `limit_or_test`.

| Likely | Only when |
|---|---|
| `bench` | the reading is outside, the latest other unit on this bench is outside on the same side, and this unit, if read on another bench, was inside there |
| `contact` | the reading is outside, the same unit on the same bench also read inside, and no other unit on this bench is outside. The sentence says a repair in between would look the same |
| `unit` | the unit was outside on this bench at least twice and on another bench, and the latest other unit on each of those benches was inside |
| `batch` | the unit has a lot number, the latest other unit of that lot is outside the limits of the other lots on the same side, and this is so on two benches |
| `design` and `limit_or_test` | never told apart: `summary` names both. Other units on at least two benches failed the same way, and the reading is inside the limits |

Amended 2026-12-22 after scoring 25 made-up histories with a known cause (tuned on 200 seeds, accepted on 200
others; wrong answers went from 999 to 1 of 5,000):

- `bench` also holds when the bench's readings have moved to that side (two standard control-chart rules: two of
  the last three past two thirds of the way to a limit, or six in a row each further) and this unit was inside on
  another bench. The rehearsal's failure needed this: the unit before it was just inside.
- A lot read on one bench only does not point to the bench. Before, a bad lot was blamed on the bench in 185 of 200.
- `design` does not hold when only one lot fails and another passes.
- A good unit just before is no longer evidence against the bench: a bench can go bad between two units.
- `design` needs two different units failing on other benches. Before, one bad unit read on both benches made every later bench
  fault "the design or the limit" (199 of 200).
- A failed unit is left out of the control limits, unless units fail alike on two benches. A unit that is bad on
  another bench too is left out of the evidence about this one.
- With the unit read on two benches, the evidence gives the difference at every condition.

If more than one row holds, none is likely and the summary says the evidence points to more than one.
`less_likely` needs a direct observation against the cause (for example a second failure on the same bench,
against `contact`; other units passing on this bench, against `design` and `limit_or_test`). Never call a
cause impossible.

No likely cause: `summary` starts "Not enough data to know the cause yet." A first unit adds "This is the first
unit, so there is nothing to compare it with."

## Next checks

`next_checks`, best first; each has `check` (an instruction naming the unit and bench) and `why` (what it tells
apart). Leave out checks already done.

1. No other unit has passed: confirm the limit and the test (compare the limit with the datasheet; check where
   the input is measured).
2. Not read again on this bench: reseat the unit and retest it on this bench.
3. Not read on another bench: retest it on another bench, named if the history or `stations/` holds one.
4. No other unit: test a second unit.
5. Bench likely: take the bench out of use, check its leads and contacts, then retest a named unit that read
   inside on another bench.

Added 2026-12-22, because following the checks could end with no cause and nothing left to do:

- The unit reads normally on another bench and no other unit has run here since: test a unit that has read normally on this bench.
- The unit is outside, and its lot has not been tried on both benches: test another unit of the lot. A unit is not named the cause while another unit of its lot is outside too.
- The reading failed and there are too few units for a normal range: measure another unit on the other bench, with the number so far.

## Text and skill

- The tool also returns `text`: summary, causes and checks as short lines, for hosts without widgets. Every
  number has its unit.
- `testerkit-debug` skill: a limit failure starts with `testerkit_diagnose`; the agent offers the next check and
  runs it only with the user's approval.
- Docs: `mcp-integration.md` (tool table and a section), generated references, CHANGELOG.

## Known gaps, stated and not solved here

- A stored reading does not say its instruments were simulated. Mock runs are stamped `development`, so the
  same-phase rule separates them from production readings, not from other development readings.
- Repairs are not recorded, so a repaired bench and a one-time contact look alike.

## Amended after review (2026-12-22, coordinator)

Running it on the real dry-run data showed these; each replaces the text above.

- One set of limits per diagnosis: the units on benches other than the failing reading's. Every reading is
  judged against it, so a clean offset between two benches still names the bench.
- "The latest other unit" is the unit measured just before or just after the reading. Otherwise repairing a
  bench would change what an old failure shows.
- A reading that passed and is not outside has no causes and no checks: it says it passed and is in range.
- "First unit" only when no other run holds this measurement. Otherwise: "No other unit was measured at these
  conditions."
- With the bench likely, checking the bench comes first.
- `text` sets the run's readings against nominal, the only clue a first unit has.
- Accepted: lot mates that fail on two benches can make both the batch and the design rows hold; the summary
  then says the evidence points to more than one cause.

## Acceptance

- Pure tests: one per table row, more than one row holding, first unit, one bench only, three units (nothing
  flagged), identical readings, a reading that passed, low-side and high-side limits.
- The dry-run numbers below give `bench` likely, naming LP-024 and LP-026 (dropout at 150 mA, mV, limit 198):
  `ldo_bench` LP-010 177.8, LP-012 180.2, LP-014 180.1, LP-016 182.9, LP-018 180.8, LP-020 182.6, LP-022 188.4,
  LP-024 191.9, LP-026 193.9, LP-030 203.2 (failed); `ldo_bench_2` LP-011 183.3, LP-013 177.7, LP-015 178.8,
  LP-017 182.0, LP-019 179.9, LP-021 178.9, LP-023 181.2, LP-030 179.2.
- One end-to-end test through stored runs that checks the MCP and HTTP objects are equal. All new tests
  together add under 10 s; report the measured time.
