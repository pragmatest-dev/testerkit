# Glossary

One sentence for each word, and the page that explains it. Use it when a word in the results or on another page doesn't mean what you expected.

## What you test

- **UUT:** the unit under test, the one board or product on the bench now, known by its serial number. [Production runs](../run-and-operate/production-runs.md)
- **Part:** the design you test, described once in `parts/`; every UUT is a copy of a part. [Parts](../set-up-the-bench/parts.md)
- **Characteristic:** one thing a part promises, such as its output voltage, with the expected value and the pins where you measure it. [Limits from a part spec](limits-from-a-part-spec.md)
- **Pin:** a named point on the part where an instrument can connect. [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md)
- **Capability:** one thing an instrument can measure or supply, with its range and accuracy, so that TesterKit can tell which station can test which part. [Capabilities and matching](../set-up-the-bench/capabilities-and-matching.md)

## What you run

- **Test:** a Python function that measures or checks something, and says how. [The pytest you need](../get-started/the-pytest-you-need.md)
- **Sequence:** a file that lists the steps of a run in order, with their settings. [Sequences](sequences.md)
- **Step:** one entry of a sequence, which runs a test, an action, a prompt or another sequence; without a sequence, each test is a step. [Sequences](sequences.md)
- **Action:** a step that does something and judges nothing, such as turning on the supply. [Sequences](sequences.md#turn-things-on-and-off)
- **Setup and cleanup:** the steps that run before and after all the others; cleanup runs even when something went wrong. [Sequences](sequences.md#turn-things-on-and-off)
- **Prompt:** a question to the operator, whose answer is saved with the run. [Operator prompts](operator-prompts.md)
- **Profile:** a named set of changes to a sequence, so that one sequence can serve several situations. [Profiles](profiles.md)
- **Phase:** a stage in a product's testing, such as development or production, plus the rules a run must meet to count as that stage. [Phases](phases.md)
- **Params:** fixed values that a step gives to its test. [Reuse a sequence](reuse-a-sequence.md)
- **Sweep:** the loop you write, a list of values to run a test at. [Sweeps](sweeps.md)
- **Vector:** one set of conditions that a sweep produces, such as 4.5 V at 1.0 A, with its own result. [Sweeps](sweeps.md#sweep-a-value)
- **Retry:** another attempt at a test that failed or errored, before the run moves on. [Retries](retries.md)
- **Mock:** a stand-in for an instrument that returns values you chose. [Mock instruments](mock-instruments.md)
- **Marker:** a line starting with `@pytest.mark.` that gives settings to the test below it. [The pytest you need](../get-started/the-pytest-you-need.md)

## What you judge by

- **Limit:** what a reading must meet to pass, usually a lowest and a highest value with a unit. [Limits](limits.md)
- **Band:** a limit or a spec that holds only under stated conditions, such as above 60 °C. [Limits that change with conditions](limits-that-change-with-conditions.md)
- **Tolerance:** how far a reading may be from the expected value, as a percentage or an amount. [Limits from a part spec](limits-from-a-part-spec.md)
- **Guardband:** a margin that makes a limit tighter, so that a meter's error can't pass a bad unit. [Limits](limits.md)

## The bench

- **Station:** one test bench and the instruments on it, described in `stations/`. [Stations](../set-up-the-bench/stations.md)
- **Role:** the name a test uses for an instrument, such as `dmm`, whichever meter is there today. [Stations](../set-up-the-bench/stations.md)
- **Definition:** a file that describes a kind of thing (a part, an instrument model, a fixture or a station), true of every copy. [Instrument definitions](../set-up-the-bench/instrument-definitions.md)
- **Asset:** one physical copy of an instrument, fixture or station, with its serial number and, if it has one, its calibration date. [Serial numbers and calibration](serial-numbers-and-calibration.md)
- **Driver:** the Python class that talks to an instrument, which you bring. [Instrument drivers](../set-up-the-bench/instrument-drivers.md)
- **Fixture, or test fixture:** what holds the UUT and connects its pins to the instruments, described in `fixtures/`. [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md)
- **pytest fixture:** something a test asks for by name, such as `dmm` or `verify`; it has nothing to do with the hardware one. [The pytest you need](../get-started/the-pytest-you-need.md)
- **Connection:** one wire in a fixture, from a pin of the part to an instrument. [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md)
- **Route:** the relays a switch closes to make a connection. [Shared instruments and switching](../set-up-the-bench/shared-instruments-and-switching.md)
- **Site:** one position on a fixture that holds a UUT; with several sites you test several units at once. [Test several units at once](several-units.md)
- **Reserve:** to keep a shared instrument, so that no other site can use it until you're done. [Shared instruments and switching](../set-up-the-bench/shared-instruments-and-switching.md)

## What gets saved

- **Run:** one time you ran your tests on one UUT, with everything that was recorded. [Runs, steps, vectors, measurements](runs-steps-vectors-measurements.md)
- **Session:** a stretch of work on a bench, which can hold several runs or none. [Sessions and runs](sessions-and-runs.md)
- **Measurement, or reading:** one number saved by `verify` or `measure`, with its name, unit and outcome. [Record a value](record-a-value.md)
- **Input:** a condition that was set, such as a swept voltage. [Record a value](record-a-value.md)
- **Output:** something noted with `observe`, such as the room temperature or a waveform. [Record a value](record-a-value.md)
- **Channel:** a signal recorded over time, as opposed to one number. [Live streams](live-streams.md)
- **Event:** one thing that happened during a run, saved with its time. [Read events](../analyze-results/read-events.md)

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
- **First-pass yield:** the share of units whose first run passed. [Yield and metrics](../analyze-results/yield-and-metrics.md)
- **Final yield:** the share of units whose latest run passed. [Yield and metrics](../analyze-results/yield-and-metrics.md)

OPEN: "reading" and "measurement" both appear in these pages for one thing. See the findings; one of them should be chosen.

WAITS: phases. The rules in the entry for Phase are the new design. Today a run that doesn't meet them is saved as `development`.

WAITS: the pages without a draft yet: links follow the topic map, and must be checked when the pages exist.
