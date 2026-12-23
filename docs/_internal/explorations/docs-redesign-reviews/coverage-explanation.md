# Explanation review of the 22 drafts

2026-12-22. Run on `2ee6bd5f`. Read as a test engineer with a little Python. Pages were not changed.

## How the pages were tested

I wrote about 80 predictions from the pages alone (`explain/predictions.txt`), then ran them in `explain/` (projects `bench`, `res`, `power_board`, `pb2`). 10 came out wrong, 9 could not be predicted because the page is silent, the rest were right. All daemons I started are stopped. Case names below (r4, o2, ...) are the keys in that file; vorder, dup, plo and m4m were added while running.

## Patterns that repeat

1. **The model is in the last list.** The 13 topic pages hold 64 "Good to know" bullets. Many are not surprises but the rule itself: what replaces what, what a failed `verify` cuts off, what an empty reading does. The style guide asks for this ("Put surprises in one list at the end"), then asks for 400 to 550 words and a last pass that only deletes. The reasons are what got deleted.
2. **Two words carry too much: "replaces" and "wins".** Limits, retry, sweeps, mocks, roles and requirement lists each combine by name and replace whole, but every page says it separately and none shows before / after. It caused or explains the retry-switched-off, lost upper limit, refused role and missing `load` cases.
3. **Rules without reasons.** Errored above failed; the call beats the profile; `pytest.fail()` is errored; an empty reading is not retried; one entry per class sweep.
4. **The dangerous case is told, not shown.** `PASSED` in pytest with an errored run is told on four pages (Outcomes, Record a value, Mock instruments, Learn 7) and shown side by side on none. Mock instruments has no output at all.
5. **Prose where a picture is due.** No page has a diagram, timeline or grid outside the two widgets. Four would do most of the work: attempt timeline (Retries), step-by-failure grid (Order), nested-loop grid (Sweeps), test -> role -> definition -> driver (Stations, Learn 7).
6. **One name for several things.** `output_voltage` is a test, a step, a reading and a characteristic in the same example (Profiles, Learn 5 and 6), exactly where the page teaches matching by name.
7. **Strong openings.** Almost every page starts with a real bench situation. Keep them. The gap is in the middle, between the opening and the syntax.

Suggested change to the style guide: add "After the first example, state the rule that lets the reader predict a case you didn't show, with its reason. Test it with three cases." Restrict the last list to real exceptions, and let the word count give way to this.

## Verdicts

| Rework | Edit, consider splitting | Edit |
|---|---|---|
| Profiles, Outcomes, Find flaky tests, Record a value (middle) | Sweeps, Learn 7, Learn 8 | the other 15 |

## Wrong predictions

| Case | From the page | What happened |
|---|---|---|
| r4 Retries | Fixture times out on try 1, passes on try 2: run passed | pytest passed, exit 0; run saved **errored** |
| o2 Outcomes | `measure` 9.0 with limits 1 to 2: failed, or at least not passed | Reading done, step and run **passed** (issue 1) |
| s3 Sweeps | 0 to 1 step 0.3 includes 1.0 | Refused with a clear message |
| q2 Sequences | False `assert` in a setup action: errored | **failed**, with a warning |
| v1 Record | First `verify` fails, second reading still recorded | Second reading missing. The page is silent; Outcomes has the rule |
| v3 Record | Second `observe` with the same name stops the test | It runs on |
| m4 Mocks | Misspelled method in a step's `mocks`: fake value ignored | Real bench: errored. With `--mock-instruments`: ignored, step **passed** |
| x1 Compare | 5 and 5.0 match | "no reading" on both sides, "outcome changed" |
| l2b Learn 2 | Empty meter answer: pytest fails | "2 passed", exit 0; run errored |
| l5b Learn 5 | Limit in test and sequence: sequence wins | The test's limit wins, no notice |

Not predictable: first vector of `context.changed` (True); two steps with one name (refused); role the bench lacks (t3 plain: `fixture not found`; l7b sequence: message about `params`); stand-in not in `choices` (refused); `auto_answers` for a question inside a test (errored in the step); reading exactly on the limit (passes); no serial (`UUT001`); one test fails and one breaks (run errored); unwired pin (KeyError, errored).

## Findings per page, most harmful first

### Retries (`retries.md`)

**EDIT. The model page, and still the best one, but not faultless.**
Good: a bench situation first, the reading that moves (3.12 V, then 3.31 V), and "What gets recorded" as attempt / reading / outcome.

1. > The last attempt decides the result, so this run **passed**.

   Problem: Not true when the first attempt failed while a fixture was connecting (case r4). pytest prints "1 passed, 1 rerun" and exits 0, but the run is saved errored. This is a product fault (see the end), and today the rule on the page predicts the wrong result.

   Better: Until it is fixed: "The last attempt decides the result. One exception: if the first try broke while a fixture was connecting, the run is saved as errored even though the retry passed."

2. > A step's `retry` replaces the one in the test. A profile's replaces both.

   Problem: "Replaces" does not say that a part you leave out goes back to its default. Case r3p: a profile with only `delay` switched retries off, and the board failed at 3.12 V.

   Better: "The whole setting is swapped, not merged. A profile that says only `retry: {delay: 1}` has no `max_retries`, so it turns retries off. Write both numbers."

3. > The exception is an empty reading: if the meter returns nothing, the step is [errored](outcomes.md) without another try.

   Problem: A rule with no reason, and it looks arbitrary next to "any failure is retried".

   Better: "A retry happens when the test stops with a failure. An empty reading doesn't stop the test: it is saved as errored and the test runs on to its end, so there is nothing to retry."

4. > Rolled yield (RTY) and DPMO count every attempt, so the failed first try makes both look worse.

   Problem: Three yield terms in two sentences, no numbers.

   Better: Use a two-row table (first-pass yield / rolled yield) for one worked batch: "Ten boards, one needs a retry. First-pass yield stays at 100%, because every board's first run passed. Rolled yield drops, because it counts the failed attempt." Run the batch and paste the figures.

5. > If every attempt fails, the test fails.

   Problem: The time cost is never added up, though the page sells a retry as cheaper than a fixed wait.

   Better: A one-line timeline: "measure 3.12 V, wait 0.5 s, measure 3.31 V, stop. A bad board costs three measurements and two waits."


### Outcomes (`outcomes.md`)

**REWORK. Every other page leans on it, and its rule for the run is stated without a reason.**
Good: "one is a problem with your bench and the other is a problem with the unit". The table has a "what to do" column.

1. > A test that checks nothing can't pass.

   Problem: Contradicted by case o2: `measure("m", 9.0, limit=1 to 2)` judged nothing, its reading says done, and the step and run say passed (issue 1). The table hints at it with "`measure` without limits" and never says what happens with them.

   Better: "`measure` never judges, even if you give it a limit. Don't give it one: today the step then says passed whatever the value was. Use `verify` when the limit matters."

2. > A run takes the worst outcome of its steps, and a step takes the worst of its readings. From worst to best:

   Problem: The order is bare. A test engineer expects a definite failure to outrank "the meter timed out", and nothing says why it does not.

   Better: "Errored ranks above failed because it means the record is incomplete: some checks gave no answer. It doesn't cancel the failure. The failed step is still listed, so a board that missed a limit still goes to repair."

3. > It tells you what to do next: ship the unit, repair it, or fix the bench and test again.

   Problem: Seven words follow as a flat list. There is no small model that generates them.

   Better: Two questions as a small decision diagram: "Did the test run to a judgement? If not: errored, terminated or aborted, depending on what stopped it. If it did: passed or failed. If it ran and had nothing to judge: done."

4. > **`pytest.fail()` counts as errored.** Use `verify` or `assert` when the unit is at fault.

   Problem: No reason, and the name says "fail".

   Better: "Only a missed `verify` or a false `assert` is a verdict on the unit. Anything else that ends a test counts as the test breaking, and that includes `pytest.fail()`."

5. > If a driver returns `None` where a reading should be, the step is saved as errored but pytest prints `PASSED`.

   Problem: The riskiest fact on the page is the second bullet of the last list, and no output is shown.

   Better: Put it beside the table as a side-by-side: pytest says `PASSED`, `testerkit show` says `errored`. "pytest only reports a test that stopped. An empty reading doesn't stop it, so trust the saved run."


### Order, dependencies and stopping (`order-dependencies-and-stopping.md`)

**EDIT. The second-best explanation in the set.**
Good: "A failure is about the unit... An error means the bench or the test is broken, so the readings after it can't be trusted" let me predict all five of my cases. "Why does a step need `requires` when..." asks the reader's own question.

1. > If `input_short` fails, nothing else starts. If `output` fails, only `load_response` is left out.

   Problem: Two cases out of the many this file allows, in prose. The reader has to simulate the rest.

   Better: Show the file beside a grid. Rows: input_short fails, output fails, output errors, led fails. Columns: the four steps, each "runs", "skipped" or "never ran". The third row teaches the default stop.

2. > Use `on_error: continue` for a step that can break without spoiling the ones after it, such as reading a room thermometer.

   Problem: Does not say what the run is called afterwards or what happens to steps that require it (d1, d3: the dependent is skipped, the rest run, the run is errored).

   Better: "The later steps run, except those that `require` this one. The run is still saved as errored, because one of its answers is missing."

3. > The limit covers one attempt at one vector.

   Problem: Correct and easy to misjudge.

   Better: "With 60 seconds, three vectors and one retry, the step can take up to six minutes, plus any retry delay."

4. > A driver that's stuck in its vendor's code may not stop until that call returns.

   Problem: Undercuts "can hold a bench all night" and stops there.

   Better: "TesterKit can only interrupt Python. If your driver can hang inside the vendor's library, set a timeout in the driver too."

5. > `testerkit validate` reports a name that comes later or doesn't exist.

   Problem: Missing reason for the rule.

   Better: "Steps run from top to bottom, so a later step has no result yet when this one starts."


### Sweeps (`sweeps.md`)

**EDIT, and split. It teaches three things: listing values, ordering slow changes, and guarding a chamber.**
Good: the chamber cost table (3 changes or 45, 1 hour or 15). It is the best use of numbers in the set.

1. > Both ends are included.

   Problem: Wrong prediction (s3). 0 to 1 in steps of 0.3 is refused: "linear step 0.3 does not land on stop 1 (last value 0.9)".

   Better: "The steps must land exactly on the stop value. From 0 to 1 in steps of 0.3 ends at 0.9, so TesterKit refuses it and suggests a step that fits. Use `count` when the number of values matters more than the spacing."

2. > Two entries make two loops, one inside the other.

   Problem: The only statement of the central idea, followed by a cut-off listing. A Python beginner needs to see the loops, and an engineer needs to see the corner.

   Better: Give the equivalent, `for vin in ...:` / `for load in ...:`, next to a 3 × 3 grid of vin by load with the one FAILED cell at 4.5 V and 1.0 A. "Entries nest; names inside one entry move together."

3. > It compares the values in the list and knows nothing about the hardware.

   Problem: Good sentence, but the first vector has no "vector before" and the page does not say what happens. It is `True` (s1). Nor does it show that an outer value is mostly unchanged.

   Better: "On the first vector everything counts as changed, so the relay is always set once." Add a four-row table: vector, vin changed, temp changed.

4. > **If several boards share a chamber, keep it.**

   Problem: "Keep it" is not a term the reader has met, and the consequence of the fix is not given.

   Better: "Reserve the chamber for the whole class. The other board then waits its turn." (Check when it is released before writing more.)

5. > Put only one entry on the class, and sweep the rest on the tests.

   Problem: No reason.

   Better: "With two entries on a class, the outer value changes at every vector today, so the chamber would soak each time."


### Sequences (`sequences.md`)

**EDIT.**
Good: "The tests say how to measure" / "The sequence says what to run and what's good enough" is a real model.

1. > The sequence says what to run and what's good enough:

   Problem: The page never says how a limit finds its reading. Everything in the file depends on it.

   Better: "Limits are matched by name. `verify("v_rail", ...)` looks for `v_rail` in the step, then at the top of the file. Misspell it and `verify` finds no limit, so the step is errored." Mark the two `v_rail`s in the code. (Issue 49: if a looser limit exists higher up, that one is used silently.)

2. > An `action` runs a function that does something and judges nothing, so its outcome is [done](outcomes.md):

   Problem: Wrong prediction (q2). An engineer will write `assert lid_closed()` in setup. It was saved as **failed**, which on the Outcomes page means "repair the unit".

   Better: "An action shouldn't judge. If it needs to check something, such as a closed lid, raise an error, so the run says errored and nobody repairs a good board." TesterKit's own warning says the same in other words: "Use `test:` for a step that judges".

3. > A limit written inside `verify(…)` beats them both, so leave limits out of the test.

   Problem: A surprising order with no reason and no example of the harm.

   Better: "The nearest one wins, and nothing is nearer than the call itself. If the test says 3.2 to 3.4 and you tighten the sequence, the board is still judged by 3.2 to 3.4 and nothing tells you."

4. > - **If a setup step breaks, no test runs.** Cleanup still does.

   Problem: No output. This is where people worry most.

   Better: Paste the run: `power_on FAILED`, `output SKIPPED (step 'output' not run: setup step 'power_on' failed)`, `power_off PASSED`.


### Profiles (`profiles.md`)

**REWORK. The weakest explanation of the 22.**
Good: "Two copies of the sequence would drift apart within a month."

1. > The later one in this list wins:

   Problem: The page holds two opposite rules and reconciles neither. For limits the profile beats the step. For `on_error` the step beats the profile (p6p, p7p). A reader who learns the list predicts the second one wrong.

   Better: "A profile does two things. Under `steps` it changes one step, and it wins. At the top, `on_fail`, `on_error` and `timeout_seconds` set the habit for steps that don't choose for themselves, so a step that does choose keeps its own."

2. > Anything you leave out stays as the sequence has it.

   Problem: True between names, false inside one. Case plo: a profile with only `low: 3.3` passed a 3.9 V rail. The correction is in the last list.

   Better: "Whatever you name is replaced whole; whatever you don't name stays. Name `v_rail` with only a `low`, and its old `high` is gone."

3. > Under `steps`, use the step names from the sequence.

   Problem: The sequence being changed is never shown, so there is no before and no after.

   Better: Three columns: the sequence's step, the profile, and what runs. Show one limit replaced, one sweep replaced and one setting untouched.

4. > There's one exception. A limit written inside the call, as in `verify("v_rail", value, limit=…)`, beats all of them, and nothing tells you.

   Problem: An exception with no reason. Same fix as in Sequences.

   Better: "The call is the last thing to run, so what it says is final. A profile can't reach inside the test."

Also: the example uses `output_voltage` for both the step and the reading, one directly under the other, so the reader can't see which level is which. Use `rail` and `v_rail`.

### Record a value (`record-a-value.md`)

**REWORK of the middle. The table is good, the example hides the rule that matters.**
Good: "ask whether a bad value should stop the unit from shipping."

1. > `testerkit show` lists the readings and how each was judged:

   Problem: The example puts `measure` before `verify` and does not say why. Case vorder: with `verify` first and failing, the input current was never recorded. The engineer loses exactly the reading that explains the failure.

   Better: "Record first, judge last. A failed `verify` ends the test, so a `measure` below it never runs, and you lose the current of the board you most want to know about."

2. > so that a year from now you can tell a promise from a note.

   Problem: A metaphor in place of the reason. "Promise" is explained on another page.

   Better: "so that a year from now you can tell a reading that was checked from one that was only written down."

3. > | Save a setting you applied | `context.configure` | No |

   Problem: The name sounds as if it sets the supply.

   Better: "`context.configure` writes the setting down. It doesn't change the supply; `psu.set_voltage` does. TesterKit can't see what you sent to your own driver, so you tell it."

4. > A second reading with the same name stops the test.

   Problem: Too general, and no reason. It holds for `verify` and `measure`; a second `observe` runs on (v3).

   Better: "A reading is found by its name, so two called `v_rail` in one test couldn't be told apart. Call them `v_rail_idle` and `v_rail_loaded`."

Also: no failing output anywhere on the page, although "Can fail the unit" is the column that matters.

### Stations (`stations.md`)

**EDIT.**
Good: "If the meter is swapped for another model, you change this file and no tests."

1. > The `definition` points at a file that says what the instrument is and which driver to load:

   Problem: Three files and one test are linked by names, in prose.

   Better: A diagram: test asks for `dmm` -> `stations/bench_1.yaml` role `dmm` (where it is) -> `instruments/tutorial_dmm.yaml` (what it is) -> `drivers/bench.py` (how to talk to it).

2. > A role you write again replaces the whole role, not one line of it.

   Problem: Stated without the consequence. Case t1: a new address alone is refused, "a role needs `type`, or a `definition` that gives one".

   Better: "To give the variant another meter address, write the whole `dmm` entry again. With only `resource_name`, TesterKit no longer knows what the instrument is and refuses the file."

3. > With one station file, there's nothing to choose.

   Problem: Leaves the hostname case open: the file is used even when its `hostname` is another computer (t2).

   Better: "The only station file is used on any computer, even if its `hostname` names a different one."

4. > - **The instruments your tests ask for connect before the first step.**

   Problem: Useful half unsaid: an instrument that no test asks for is not touched (t4). A role the bench lacks is not mentioned; it gives `fixture 'scope' not found` (t3), which does not mention the station.

   Better: "An instrument no test asks for isn't connected, so a broken load doesn't stop a voltage check. If a test asks for a role this bench doesn't have, pytest says `fixture 'scope' not found`: look in the station file."


### Mock instruments (`mock-instruments.md`)

**EDIT, plus a failure to show. The page has no output at all.**
Good: "A mock proves that your test runs. It says nothing about the unit." It is the best single sentence in the set. The "Saved as production?" table is right too.

1. > This works on a real bench too: everything else is measured and this one method is faked.

   Problem: The spelling warning covers only the station file. Case m4: misspell the method in a step's `mocks` with `--mock-instruments` and the fake value is silently ignored; the step passes at 0.12 A. On real instruments it errors.

   Better: "Check that the step fails. If it still passes, look at the spelling of the method first: with `--mock-instruments`, a wrong name is ignored."

2. > A method you didn't list, or misspelled, returns nothing.

   Problem: It sounds as if `set_voltage` must be listed too.

   Better: "Setting a voltage on a mock does nothing, and that's fine. Only a method your test reads from needs a value."

3. > Every instrument in the [station file](../set-up-the-bench/stations.md) is replaced.

   Problem: Nothing says what wins when the station and the step both give a value (the step does, m1).

   Better: "The station file gives the everyday reading, and a step's `mocks` overrides it for that step."

4. > To see your test catch a bad board, you need a bad reading in one place.

   Problem: Right motive, then no result.

   Better: Paste the failure line, `input_current = 0.5 A fails limit ...`, and say "That is the pass you wanted: the test caught it."


### Serial numbers and calibration (`serial-numbers-and-calibration.md`)

**EDIT.**
Good: "Someone borrows the meter and puts another back at the same address."

1. > When TesterKit connects, it compares the model the instrument reports with the one in its `instruments/` file.

   Problem: The next question is "and if it is the same model?" Case c4: it runs, with only "no calibration record" as a clue.

   Better: "A second meter of the same model passes this check. If it has no calibration file, you only get a warning. Write the serial number in the station file if only one meter will do."

2. > The due date belongs to one physical meter, not to a model or a bench.

   Problem: The right idea, placed after two other files that also describe "the meter".

   Better: A three-row table near the top: `instruments/` is the model, `stations/` is the place on this bench, `assets/` is the one physical meter with its serial number and due date.

3. > This replaces the built-in list for production, so include the other requirements you rely on.

   Problem: Tells the reader to rely on something not shown.

   Better: Show the complete list to paste, and say "If you write only this line, it is the only thing production still requires."

4. > **Commit your work first.** With uncommitted changes, a production run is saved as `development`, and an overdue meter only gets a warning.

   Problem: No reason, and it looks unrelated to calibration.

   Better: "A production result must name the exact version of the test that made it. With uncommitted changes there is none, so..." Learn 8 already says this well.

Also: no calibration warning is shown. Paste `ConfigWarning: dmm: no calibration record` and what to do about it.

### Operator prompts (`operator-prompts.md`)

**EDIT.**
Good: "People get tired, and meters don't." Writing advice comes with reasons.

1. > Any other question in a sequence needs a stand-in, or the run stops before the first step.

   Problem: Case a4: a question asked inside a test starts, then errors in that step ("prompt 'Pick' has no stand-in answer"). The page never shows `auto_answers`, which that case needs.

   Better: "For a question inside a test, put `auto_answers: {name: value}` on its step. That one is only noticed when the test asks."

2. > With a `limit`, the answer is judged like any reading.

   Problem: Without a limit: not said. pytest prints `PASSED` for "seat the board", the saved step says done (a3).

   Better: "Without one, the answer is only written down and the step is done. `seat_board` proves that someone pressed Confirm, not that the board is seated."

3. > On a build server, where `CI` is set, a prompt with no timeout ends the run at once.

   Problem: No reason.

   Better: "Nobody can answer there, so waiting would hang the build for good."

4. > Cleanup runs in order, so if the prompt comes first, the supply stays on until someone answers.

   Problem: A safety point buried in a five-sentence callout.

   Better: Show it as a timeline of two orders: "supply off, then ask" and "ask, then supply off (live board until someone answers)".


### Find flaky tests (`find-flaky-tests.md`)

**REWORK. The idea is good and arrives after 33 lines of Python.**
Good: "First / second / third run" ripple table, and the cause table.

1. > It needed another try in 2 of the 9 runs in this example.

   Problem: The reader never sees the nine runs, so neither the script nor its result can be checked by eye.

   Better: Start with the nine runs as a small table (unit, run, test, attempts, result) and circle the two signs in it. Then: "This script does the same over your last 200 runs."

2. > These readings sit on either side of the limit, so the unit is marginal. The test is doing its job.

   Problem: Two problems. The page has just listed `test_ripple` as flaky by its own definition. And a 0.7 mV spread may be the meter, not the unit; a hardware reader will object.

   Better: "The readings differ by 0.7 mV. Measure one point ten times: if the meter alone moves that much, the test can't decide at this limit. If it repeats much better than that, the unit really is on the edge."

3. > failed = seen.count("failed") + seen.count("errored")

   Problem: A timeout is reported as "1 failed" (f2), though every other page keeps the two apart, and the cause table then asks you to separate them.

   Better: Print three counts: "1 passed, 0 failed, 1 errored". "Errors point at the bench, so look at those first."

4. > Two signs give a flaky test away.

   Problem: A swept test is judged as one step. When 4.5 V failed and 5.0 V passed, the list says only `test_swept` (f1).

   Better: "The list names the test, not the voltage. Open the run to see which vector changed."

Also: `defaultdict` and a sorted `lambda` are too much for a reader with a little Python. Until there is a command, move the script to the end of the page and give the reading of its output first.

### Compare two runs (`compare-runs.md`)

**EDIT. Same shape problem as the flaky page, less severe.**
Good: "The more that differs between them, the less each difference tells you."

1. > The reading at 5.0 V is compared with the other run's reading at 5.0 V, even if the sweep has changed.

   Problem: Wrong prediction (x1). A sweep written `[5]` in one run and `[5.0]` in the other does not match: both show as "no reading" and "outcome changed".

   Better: "The values must be written the same way: `5` and `5.0` count as different inputs."

2. > The small shifts in `i_idle` and `ripple` are what you'd expect between two different units.

   Problem: Asserted. Why is 5 mV small and not a clue?

   Better: "Is a shift small? Compare it with the room left to the limit, or with a third good board. Ripple went from 32 to 37 mV with a limit of 50, so it used a quarter of what was left (5 of 18 mV)."

3. > | One reading moved a lot | The part of the board that reading covers |

   Problem: "A lot" has no measure.

   Better: "One reading moved much further than it does between good boards."

4. > This script prints the readings that differ:

   Problem: `k[6:]` and tuple comparison, no explanation of the method.

   Better: One sentence first: "It pairs each reading with the same reading in the other run, by test, name and input values, and prints the pairs that differ."


### Learn 1. Measure a rail (`learn/1-measure-a-rail.md`)

**EDIT.**
Good: "Where it comes from" column.

1. > The current says **done**, which means it was recorded and nobody judged it.

   Problem: The consequence is missing. Case l1b: 9 A was recorded and the run still says passed.

   Better: "Had it read 9 A, this run would still say passed. In step 6 we give it a limit."

2. > Give the run your board's serial number, so you can find its results later:

   Problem: Leaving it out is silent (l1c saves `UUT001`).

   Better: "Leave it out and the run is saved as `UUT001`, the same name as every other board you forgot to name."

3. > The names in brackets are how a test asks for what it needs:

   Problem: No picture of who calls the test.

   Better: "pytest reads the names, prepares each one and calls your test with them. You never call the test yourself."


### Learn 2. Watch it fail (`learn/2-watch-it-fail.md`)

**EDIT. The strongest Learn page: it breaks the bench on purpose and shows both results.**

1. > - **errored:** we never got a reading. Look at the bench.

   Problem: Predicts wrongly that pytest will complain. Case l2b: a driver that returns `None` prints "2 passed" and exits 0; only the saved run says errored.

   Better: Add a third break, or one sentence: "A meter that answers with nothing is worse: pytest says passed and only the saved run says errored. That is why we look at `testerkit runs` and not only at pytest."

2. > In both runs `test_input_current` still ran. One bad reading doesn't stop the rest, so you get the whole picture from one run.

   Problem: True for plain pytest, untrue for an error once there is a sequence (step 5).

   Better: Add "In step 5 we'll change that for errors."

3. > pytest calls both of these "failed". TesterKit doesn't:

   Problem: What if both happen in one run? Case l2a: errored.

   Better: "If one test fails and another breaks, the run says errored. The failed test is still in its list."


### Learn 3. Swap in your driver (`learn/3-swap-in-your-driver.md`)

**EDIT.**
Good: the closing callout about 0 A recorded "without complaint" (confirmed, l3b).

1. > A test asks for `psu` and `dmm` by name, and `tests/conftest.py` decides what it gets.

   Problem: The mechanism is one step short for a newcomer.

   Better: "The function's name is the link: pytest sees `dmm` in the test, finds the function called `dmm` and passes in what it returns."

2. > # the regulator needs about 1.1 V of headroom

   Problem: The most important fact for step 4 is a code comment.

   Better: One sentence with numbers under the code: "Below about 4.4 V in, the output follows the input down, 1.1 V below it."

3. > The line after `yield` runs when the test is over, even if it failed.

   Problem: A timeline would do more.

   Better: "make the supply -> `yield` -> the test runs -> turn it off, whatever happened."


### Learn 4. Sweep the input (`learn/4-sweep-the-input.md`)

**EDIT.**
Good: "Decide what it means" separates a finding from a fault.

1. > The board is fine from 4.5 V up.

   Problem: Overclaims from three passing values. 4.3 V passes too and 4.2 V fails (l4).

   Better: "It passes at the three voltages we tried from 4.5 V up, and fails at 4.0 V. The edge is somewhere between; sweep finer there to find it."

2. > At 4.0 V the regulator runs out of headroom and the output drops to 2.9 V.

   Problem: Right reason, no table.

   Better: A two-column table, input and output: 4.0/2.9, 4.5/3.31, 5.0/3.31, 5.5/3.31.

3. > One bad vector doesn't hide the others, and `vin` is saved with every reading.

   Problem: Changes in step 5 when a vector errors (l4 against l5a), and nothing links the two.

   Better: "This holds for a missed limit. An instrument error is treated differently once we use a sequence."


### Learn 5. Move settings into a sequence (`learn/5-move-settings-into-a-sequence.md`)

**EDIT.**
Good: "What's left says how to measure, and nothing about how much is enough."

1. > - **limits** are matched by name: `verify("output_voltage", …)` finds `output_voltage` here.

   Problem: The step, the test and the reading are all called `output_voltage`, so the reader can't tell which name does the matching. No mismatch is shown.

   Better: "It is the name inside `verify` that counts, not the step's name. Misspell it and you get `verify('vout', ...) has no limit`."

2. > ## Take the settings out of the test

   Problem: No reason. Case l5b: a limit left in the test silently wins over the sequence.

   Better: "Don't leave the old limit in the test. It would win, and changing the sequence would do nothing."

3. > A missed limit doesn't stop the steps after it, but an error does, such as a meter that doesn't answer.

   Problem: A good reason follows, but it reverses steps 2 and 4 without saying so.

   Better: "In step 2 the other test ran on after the meter died. With a sequence it won't."


### Learn 6. Describe the part (`learn/6-describe-the-part.md`)

**EDIT.**
Good: opens with "Where did 3.135 V come from?" and ends by checking the limits used.

1. > The names do the work.

   Problem: Never shows them failing to (l6b: `verify('vout', ...) has no limit`, and the sequence stops).

   Better: "If no characteristic has that name, `verify` has nothing to judge by and the step is errored."

2. > | `pct_reading` | The tolerance, as a percentage of the value |

   Problem: The arithmetic the page is about is never done on it.

   Better: "5% of 3.3 V is 0.165 V, so the limits are 3.135 and 3.465 V: the numbers we typed by hand."

3. > A limit there wins over the part.

   Problem: No reason given (confirmed, l6a).

   Better: "The part says what the board promises. The sequence says what this test accepts, and it is the more specific of the two."


### Learn 7. Connect real instruments (`learn/7-connect-real-instruments.md`)

**EDIT, consider splitting. Five new files: definitions, station, action, cleanup, assets.**
Good: "This step is easy to miss" says what silently goes wrong.

1. > Our instrument addresses are buried in `conftest.py`.

   Problem: Four kinds of file follow with no map.

   Better: The Stations diagram, kept in view: test -> role -> definition -> driver, plus asset -> the one physical meter.

2. > Nothing does that now, so give the sequence a **cleanup** step.

   Problem: A change in behaviour passes unnoticed: the supply used to go off after every test and now stays on between steps.

   Better: "The supply now stays on from the first step to the last, and goes off once at the end. If a step must start from off, turn it off in that step."

3. > An **action** does something and judges nothing.

   Problem: pytest prints `PASSED` for it, the saved step says done.

   Better: "pytest prints PASSED for it. In the results it says done, because nothing was judged."


### Learn 8. Run it in production (`learn/8-run-it-in-production.md`)

**EDIT, consider splitting. Wiring and production rules are two lessons.**
Good: "See it refuse". The refusal is caused on purpose, shown and closed with "there's no result to argue about later".

1. > Now a test can ask for a pin on the board, and get whatever is wired to it:

   Problem: Why bother? The tests already worked with `psu` and `dmm`, and `pins["VIN"].measure_current()` looks odd: a pin that measures.

   Better: "`pins["VOUT"]` is the meter, because the file says the meter is wired to VOUT. Move the wire to another instrument and only the file changes."

2. > Two of these are checked while the run goes on: if a reading has no limit, or no link to the spec, its step doesn't pass.

   Problem: The other three are left hanging.

   Better: Add a "Checked" column to the table: before the first step / while it runs.

3. > Our tests ask for the meter and trust that it's on the output pin.

   Problem: A pin that isn't wired is not covered (l8a).

   Better: "Ask for a pin that isn't in the file and the step is errored: `No fixture connection for UUT pin 'GND'`."


### Learn 9. Read the results (`learn/9-read-the-results.md`)

**EDIT.**
Good: "3.05 V at every input voltage while the current is normal, so the regulator is the first suspect" is the reasoning the reader came for.

1. > We have five here, because `PB-0001` from the last step counts too, and four of them passed.

   Problem: Runs and boards are the same number here, so the difference between FPY and Final is invisible (80 / 80).

   Better: Retest PB-0103 with a good reading, then read the row again. In my replay with two boards, one of them retested, FPY stayed at 50% and Final went to 100%. "FPY remembers the first try. Final only asks how it ended."

2. > Open `PB-0103` with `testerkit show`, or click it on the **Results** page.

   Problem: The evidence for the conclusion is not shown.

   Better: Paste the four readings of PB-0103.

3. > [Yield and metrics](../analyze-results/yield-and-metrics.md) explains the other columns.

   Problem: A wide row with unexplained RTY, DPMO and DPPM.

   Better: Cut those columns from the pasted output, as step 1 does ("We've left out a few columns here").


## Techniques worth borrowing

Opened and summarised with a page reader on 2026-12-22; look at the pages before copying a layout.

| Page | Technique | Use it on |
|---|---|---|
| Playwright, "Retries" (playwright.dev/docs/test-retries) | The same three tests followed step by step with and without retries, as a text timeline; names passed / flaky / failed before showing the log | Retries, Find flaky tests. It also resets after a failure, so saying what is **not** reset matters |
| Docker Compose, "Merge" (docs.docker.com/reference/compose-file/merge) | Each rule as base file, override file, result; then what would happen without the special tag | Profiles, Stations `base`, step limits |
| Playwright, "Projects" (playwright.dev/docs/test-projects) | Numbered running sequence, and what never runs when a dependency fails | Order, dependencies and stopping |
| GitHub Actions, "Control jobs with conditions" (docs.github.com) | A callout that a skipped job reports success and so cannot block a merge | Outcomes: skipped steps in a passed run |
| GitLab, "Job control" (docs.gitlab.com/ci/jobs/job_control) | Matrix YAML next to the list of jobs it creates | Sweeps |
| pytest, "How to parametrize" (docs.pytest.org) | One deliberate failure in the first example, so the inputs show up in the failure | Sweeps, Record a value |
| pytest, "About fixtures" (docs.pytest.org) | Follows which fixtures still run after one breaks | Retries, Learn 3 |
| Kubernetes, "Pod lifecycle" (kubernetes.io) | The whole path through the states in one opening sentence; warns what the state does not tell you | Outcomes |
| Apache Airflow, "Dags" (airflow.apache.org) | Diagram of four tasks before any code; shows a join skipped by surprise, then the fix | Order, `requires` |
| Python, "unittest.mock examples" (docs.python.org) | Names the risk (tests keep passing after the method is renamed), then shows the mock refusing | Mock instruments, spelling |
| Stripe, "Testing" (docs.stripe.com/testing) | Table from input to outcome, failures given as much room as success | Mock instruments: value, outcome, saved as |
| Google SRE Workbook, "Alerting on SLOs" (sre.google) | One example improved in stages, with worked numbers and a table of good and bad each time | Find flaky tests, Learn 9 |
| Prometheus, "Histograms and summaries" (prometheus.io) | Thought experiment with a value just beside a boundary | Find flaky tests: 49.7 / 50.4 mV |
| git bisect manual (git-scm.com) | Worked session before the options | Compare two runs |
| Rust Book, guessing game (doc.rust-lang.org) | Lets the program fail, reads the error, then fixes it | Learn 2, 5 and 6: misspell a name on purpose |
| Docker workshop (docs.docker.com/get-started/workshop) | Do it by hand once, then let the file do it | Learn 5 and 7 |

For Stations, Serial numbers, Operator prompts and Production I found no public page that explains the idea better than the draft does; GitHub's "Review deployments" page was opened for prompts and is only a procedure.

## Product faults met (not in the issue list as far as I can see)

1. **A run that recovered on a retry is saved as errored** when the first attempt broke in a fixture's setup. pytest exits 0. Reproduced in a sequence (r4) and in plain pytest (r4b). A good unit gets no pass, and pytest and the record disagree.
2. **A misspelled method in a step's `mocks` is silently ignored with `--mock-instruments`** (m4m). On real instruments the same line errors with the wrong name.
3. When the station has no `dmm`, a sequence's error says to give `dmm` under `params` or a default in the test, and does not mention the station (l7b).
4. A `[5]` sweep and a `[5.0]` sweep export as different inputs, so runs don't line up (x1). Minor.
