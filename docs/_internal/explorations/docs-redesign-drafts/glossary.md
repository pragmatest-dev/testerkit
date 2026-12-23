# Glossary

One sentence for each word, and the page that explains it. Use it when a word in the results or on another page doesn't mean what you expected.

## What you test

- **UUT:** the unit under test, the one board or product on the bench now, known by its part number and serial number. [What makes results comparable](what-makes-results-comparable.md#the-same-unit)
- **Part:** the design you test, described once in `parts/`; every UUT is a copy of a part. [Parts, stations and fixtures](parts-stations-and-fixtures.md)
- **Part number:** the name of a product, such as `PB-100`. Two products may use the same serial numbers, so TesterKit looks at both. [What makes results comparable](what-makes-results-comparable.md#the-same-unit)
- **Revision:** a version of a product's design, such as B. [Several products on one bench](../run-and-operate/several-products-on-one-bench.md#one-file-for-each-revision)
- **Serial number:** the number of one unit. All its runs are found by it. [Traceability](../run-and-operate/traceability.md#one-serial-number)
- **Lot:** units made together, from the same materials. A bad lot shows as many failures at once. [Production runs](../run-and-operate/production-runs.md#ask-for-more-than-a-serial-number)
- **Known good unit:** a unit whose readings you know, used to check the bench. [When a unit fails](../run-and-operate/when-a-unit-fails.md#find-out-if-its-the-bench)
- **Characteristic:** one thing a part promises, such as its output voltage, with the expected value and the pins where you measure it. [Limits from a part spec](../build-tests/limits-from-a-part-spec.md)
- **Pin:** a named point on the part where an instrument can connect. [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md)
- **Capability:** one thing an instrument can measure or supply, with its range and accuracy, so that TesterKit can tell which station can test which part. [Instrument definitions](../set-up-the-bench/instrument-definitions.md)

## What you run

- **Test:** a Python function that measures or checks something, and says how. [The pytest you need](../get-started/the-pytest-you-need.md)
- **Sequence:** a file that lists the steps of a run in order, with their settings. [Sequences](../build-tests/sequences.md)
- **Call:** a step that runs another sequence. [Reuse a sequence](../build-tests/reuse-a-sequence.md#call-it)
- **Step:** one entry of a sequence, which runs a test, an action, a prompt or another sequence; without a sequence, each test is a step. [Sequences](../build-tests/sequences.md)
- **Action:** a step that does something and judges nothing, such as turning on the supply. [Sequences](../build-tests/sequences.md#turn-things-on-and-off)
- **Setup and cleanup:** the steps of a sequence that run before and after all the others. The code after `yield` in a pytest fixture is cleanup too. Cleanup runs even when something went wrong. [Sequences](../build-tests/sequences.md#turn-things-on-and-off)
- **Prompt:** a question to the operator, whose answer is saved with the run. [Operator prompts](../build-tests/operator-prompts.md)
- **Auto-confirm:** TesterKit answers the prompts itself, with the answers you wrote; allowed only in `development`. [Operator prompts](../build-tests/operator-prompts.md#run-without-an-operator)
- **Profile:** a named set of changes to a sequence, so that one sequence can serve several situations. [Profiles](../build-tests/profiles.md)
- **Phase:** a stage in a product's testing, such as development or production, plus the rules a run must meet to count as that stage. [Phases](phases.md)
- **Params:** fixed values that a step gives to its test. [Reuse a sequence](../build-tests/reuse-a-sequence.md)
- **Sweep:** the loop you write, a list of values to run a test at. [Sweeps](../build-tests/sweeps.md)
- **Vector:** one set of conditions that a sweep produces, such as 4.5 V at 1.0 A, with its own result. [Runs, steps, vectors, measurements](runs-steps-vectors-measurements.md)
- **Condition:** something that changes a reading, such as the load or the temperature. [What makes results comparable](what-makes-results-comparable.md#the-same-conditions)
- **Retry:** another attempt at a test that failed or errored, inside the same run. [Retries](../build-tests/retries.md)
- **Retest:** a new run of a unit that was tested before. [What makes results comparable](what-makes-results-comparable.md#retry-retest-and-sweep)
- **Rehearsal:** a run that follows a phase's rules and is saved as `development`, so it doesn't count. [Phases](phases.md#try-a-production-run-without-it-counting)
- **Mock:** what takes the place of an instrument and returns values you chose. [Mock instruments](../build-tests/mock-instruments.md)
- **Marker:** a line starting with `@pytest.mark.` that gives settings to the test below it. [The pytest you need](../get-started/the-pytest-you-need.md)

## What you judge by

- **Spec:** what the product promises its user. A limit is what one test accepts. [Where a limit comes from](where-a-limit-comes-from.md#the-promise-and-the-test)
- **Limit:** what a reading must meet to pass, usually a lowest and a highest value with a unit. [Limits](../build-tests/limits.md)
- **Nominal:** the value you expect. On its own it's no limit. [Where a limit comes from](where-a-limit-comes-from.md#nominal-alone-is-not-a-limit)
- **Band:** a limit or a spec that holds only under stated conditions, such as above 60 °C. [Limits that change with conditions](../build-tests/limits-that-change-with-conditions.md)
- **Tolerance:** how far a reading may be from the expected value, as a percentage or an amount. [Limits from a part spec](../build-tests/limits-from-a-part-spec.md)
- **Guardband:** an amount taken off a limit, so that a meter's error is less likely to pass a bad unit. [How far to trust a result](how-far-to-trust-a-result.md#is-the-meter-good-enough-for-this-limit)
- **Accuracy:** how far a meter's reading may be from the true value. [How far to trust a result](how-far-to-trust-a-result.md#is-the-meter-good-enough-for-this-limit)
- **Calibration:** comparing a meter with a better reference, on one day. [How far to trust a result](how-far-to-trust-a-result.md#what-calibration-tells-you)
- **Marginal unit:** a unit so close to a limit that it sometimes passes and sometimes fails. [How far to trust a result](how-far-to-trust-a-result.md#repeating-until-it-passes)

## The bench

- **Station:** one test bench and the instruments on it, described in `stations/`. [Stations](../set-up-the-bench/stations.md)
- **Role:** the name a test uses for an instrument, such as `dmm`, whichever meter is there today. [Stations](../set-up-the-bench/stations.md)
- **Definition:** a file that describes a kind of thing (a part, an instrument model, a fixture or a station), true of every copy. [Instrument definitions](../set-up-the-bench/instrument-definitions.md)
- **Asset:** one physical copy of an instrument, fixture or station, with its serial number and, if it has one, its calibration date. [Serial numbers and calibration](../set-up-the-bench/serial-numbers-and-calibration.md)
- **Driver:** the Python class that talks to an instrument, which you bring. [Instrument drivers](../set-up-the-bench/instrument-drivers.md)
- **Fixture, or test fixture:** what holds the UUT and connects its pins to the instruments, described in `fixtures/`. [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md)
- **pytest fixture:** something a test asks for by name, such as `dmm` or `verify`; it has nothing to do with the hardware one. [The pytest you need](../get-started/the-pytest-you-need.md)
- **Connection:** one wire in a fixture, from a pin of the part to an instrument. [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md)
- **Route:** the relays a switch closes to make a connection. [Shared instruments and switching](../set-up-the-bench/shared-instruments-and-switching.md)
- **Site:** one position on a fixture that holds a UUT; with several sites you test several units at once. [Test several units at once](../build-tests/several-units.md)
- **Reserve:** to keep a shared instrument, so that no other site can use it until you're done. [Shared instruments and switching](../set-up-the-bench/shared-instruments-and-switching.md#how-long-an-instrument-is-kept)

## What gets saved

- **Run:** one time you ran your tests on one UUT, with everything that was recorded. [Runs, steps, vectors, measurements](runs-steps-vectors-measurements.md)
- **Session:** a stretch of work on a bench, which can hold several runs or none. [Sessions and runs](sessions-and-runs.md)
- **Background service, or daemon:** a program TesterKit starts by itself to keep the lists of runs up to date. It never holds the only copy of a result. [When something goes wrong](../run-and-operate/when-something-goes-wrong.md#the-screens-or-lists-look-wrong)
- **Measurement, or reading:** one number saved by `verify` or `measure`, with its name, unit and outcome. [Record a value](../build-tests/record-a-value.md)
- **Input:** a condition that was set, such as a swept voltage. [Record a value](../build-tests/record-a-value.md)
- **Output:** something noted with `observe`, such as the room temperature or a waveform. [Record a value](../build-tests/record-a-value.md)
- **Trend:** one reading followed over days, to see it move before anything fails. [Explore measurements](../analyze-results/explore-measurements.md#ask-other-questions)
- **Channel:** a signal recorded over time, as opposed to one number. [Live streams](../build-tests/live-streams.md)
- **Instrument channel:** one input or output of an instrument, such as input 2 of a meter; it has nothing to do with a recorded channel. [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md)
- **Event:** one thing that happened during a run, saved with its time. [Read events](../analyze-results/read-events.md)
- **Operator UI:** TesterKit's own screens in a web browser, for starting tests and reading results. `testerkit serve` starts it. [Operator UI tour](../run-and-operate/operator-ui-tour.md)

## How it ended

- **Outcome:** the one word that says how a reading, vector, step or run ended. [Outcomes](outcomes.md)
- **Passed:** something was judged, and all of it was good.
- **Failed:** something was judged, and it was bad.
- **Errored:** the test broke or got no reading, so it can't tell you about the unit.
- **Done:** it ran, and nothing was judged.
- **Skipped:** it was left out for a reason, and the reason is saved.
- **Terminated:** a person stopped the run, and cleanup was tried.
- **Aborted:** the program was killed before cleanup finished.
- **Never ran:** the run ended before this step's turn; it's not an outcome. [Outcomes](outcomes.md#steps-that-never-ran)
- **Verdict:** passed or failed, the only two outcomes that say something about the unit. [Outcomes](outcomes.md#two-questions-decide-it)
- **First-pass yield:** of the units that got a verdict, the share whose first run passed. [Yield and metrics](../analyze-results/yield-and-metrics.md)
- **Final yield:** of the units that got a verdict, the share whose latest run passed. [Yield and metrics](../analyze-results/yield-and-metrics.md#first-pass-and-final-yield)
- **Rolled yield, or RTY:** the pass rates of all steps, multiplied. [Yield and metrics](../analyze-results/yield-and-metrics.md#rolled-yield-rty)
- **Ppk:** how much room is left between the readings and the nearer limit. [Yield and metrics](../analyze-results/yield-and-metrics.md#ppk-how-much-room-is-left)

OPEN: "reading" and "measurement" both appear in these pages for one thing. See the findings; one of them should be chosen.

WAITS: phases. The rules in the entry for Phase are the new design. Today a run that doesn't meet them is saved as `development`.

WAITS: metrics rules (Y229). Today a run that errored or was stopped counts against yield.

WAITS: Limits from a part spec isn't written yet. Part and Capability link to the nearest page until Parts and Capabilities and matching exist.
